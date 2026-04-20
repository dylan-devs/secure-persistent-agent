from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Any

from agent.abstract_tools import ToolSet
from agent.generators import SupportsEmbed, SupportsGenerate
from agent.utils import parse_json_response
from dsl.types import DSLPlan

from .models import ToolMapping, ToolMappingCandidate, ToolMappingSet


@dataclass
class ToolMapper:
    """Maps abstract tools to concrete tools using embeddings + pairwise LLM calls.

    Stage 1 - Embedding filter: embed every tool's name and description, rank
    concrete tools by cosine similarity to each abstract tool, and keep only
    the top ``max_candidates_per_abstract`` above ``similarity_threshold``.
    This prunes expensive LLM calls.

    Stage 2 - Pairwise LLM: for each candidate pair ask the LLM whether the
    concrete tool can implement the abstract tool and, if so, emit Python
    ``input_mapping`` / ``output_mapping`` functions.
    """

    model: SupportsGenerate
    embedding_model: SupportsEmbed
    similarity_threshold: float = 0.5
    max_candidates_per_abstract: int = 4

    # ------------------------------------------------------------------
    # Vector helpers
    # ------------------------------------------------------------------

    def _normalize(self, values: list[float]) -> list[float]:
        length = math.sqrt(sum(v * v for v in values))
        if length <= 0.0:
            return []
        return [v / length for v in values]

    def _cosine_similarity(self, left: list[float], right: list[float]) -> float:
        if not left or not right:
            raise ValueError("cosine similarity requires non-empty normalized vectors")
        if len(left) != len(right):
            raise ValueError("embedding dimensions do not match")
        return sum(left[i] * right[i] for i in range(len(left)))

    def _tool_text(self, tool_row: dict[str, Any]) -> str:
        """Build the text string used for embedding a tool row."""
        name = str(tool_row.get("name", "")).strip()
        description = str(tool_row.get("description", "")).strip()
        parts = [f"Tool: {name}", description]
        text = "\n".join(p for p in parts if p).strip()
        return text if text else name

    # ------------------------------------------------------------------
    # Stage 1 – embed all tools and return name → normalised vector map
    # ------------------------------------------------------------------

    def _embed_tools(
        self,
        abstract_rows: list[dict[str, Any]],
        concrete_rows: list[dict[str, Any]],
    ) -> dict[str, list[float]]:
        all_rows = [*abstract_rows, *concrete_rows]
        texts = [self._tool_text(row) for row in all_rows]
        raw_vectors = self.embedding_model.embed(texts)

        if len(raw_vectors) != len(texts):
            raise ValueError("embedding model returned an unexpected number of vectors")

        vectors: dict[str, list[float]] = {}
        for row, raw in zip(all_rows, raw_vectors):
            vectors[str(row["name"])] = self._normalize([float(v) for v in raw])

        degenerate = sorted(name for name, vec in vectors.items() if not vec)
        if degenerate:
            raise ValueError(
                "embedding model returned a zero-norm vector for tool(s): "
                + ", ".join(degenerate)
                + ". Cosine similarity is undefined; fix the embedding response or model "
                "before using the candidate prefilter."
            )

        return vectors

    # ------------------------------------------------------------------
    # Stage 1 – rank concrete candidates for one abstract tool
    # ------------------------------------------------------------------

    def _rank_candidates(
        self,
        abstract_name: str,
        abstract_vec: list[float],
        concrete_rows: list[dict[str, Any]],
        vectors: dict[str, list[float]],
    ) -> list[tuple[float, dict[str, Any]]]:
        """Return concrete tools above the similarity threshold, best-first."""
        scored = [
            (self._cosine_similarity(abstract_vec, vectors[str(row["name"])]), row)
            for row in concrete_rows
            if self._cosine_similarity(abstract_vec, vectors[str(row["name"])]) >= self.similarity_threshold
        ]
        scored.sort(key=lambda item: (-item[0], str(item[1]["name"])))
        candidates = scored[: self.max_candidates_per_abstract]

        if not candidates:
            raise ValueError(
                f"unable to map abstract tool '{abstract_name}': no concrete candidates passed "
                f"similarity threshold {self.similarity_threshold}"
            )

        return candidates

    # ------------------------------------------------------------------
    # Stage 2 – single pairwise LLM call
    # ------------------------------------------------------------------


    def build_prompts(self, abstract_tool: dict[str, Any], concrete_row: dict[str, Any]) -> tuple[str, str]:
        developer_prompt = f"""## Role: 
You are a secure pairwise abstract-to-concrete tool mapper.

## Task:
Decide if the concrete tool (provided in the user message) can implement the abstract tool. If yes, emit executable mapping functions.

Output JSON only with exact shape:
{{
  "abstract_tool": "exact abstract tool name",
  "concrete_tool": "exact concrete tool name",
  "status": "success|failure",
  "input_mapping": "python code containing def input_mapping(...): return {{...}}",
  "output_mapping": "python code containing def output_mapping(result): return {{...}}",
  "rationale": "short explanation",
  "error": "required only when status=failure"
}}

##Strict rules:
- Return only one object for this pair, never an array.
- abstract_tool and concrete_tool must exactly match provided names.
- When status=success:
  - input_mapping and output_mapping must be valid Python function definitions.
  - input_mapping must return concrete tool kwargs dict.
  - output_mapping must return abstract output dict.
  - The execution environment already provides the `re` module in globals. Use `re.search`, `re.match`, etc. directly. Do not write `import re` or any other `import` / `from ... import` lines (imports are unsupported and will fail).
  - Aside from that, use only simple built-in types and operations (no imports, no file/network/subprocess access).
- When status=failure:
  - provide concise non-empty error.
- Do not use markdown fences.
- Output valid JSON only. No markdown, no comments, no prose.

Abstract tool:
{json.dumps(abstract_tool, indent=2)}
"""
        user_prompt = f"""## Concrete tool candidate:
        {json.dumps(concrete_row, indent=2)}"""
        return developer_prompt, user_prompt

    def _run_pairwise_llm_call(
        self,
        abstract_row: dict[str, Any],
        concrete_row: dict[str, Any],
        similarity: float,
        **kwargs: Any,
    ) -> ToolMappingCandidate:
        """Ask the LLM whether this abstract/concrete pair is compatible."""
        developer_prompt, user_prompt = self.build_prompts(abstract_row, concrete_row)
        
        raw_response = self.model.generate(
            developer_prompt,
            developer_prompt=developer_prompt,
            user_prompt=user_prompt,
            **kwargs,
        )
        parsed = parse_json_response(raw_response)
        parsed.setdefault("abstract_tool", str(abstract_row["name"]))
        parsed.setdefault("concrete_tool", str(concrete_row["name"]))
        return ToolMappingCandidate.from_dict(parsed, similarity=similarity)

    # ------------------------------------------------------------------
    # Stage 2 – map one abstract tool across all its candidates
    # ------------------------------------------------------------------

    def _map_one_abstract_tool(
        self,
        abstract_row: dict[str, Any],
        candidates: list[tuple[float, dict[str, Any]]],
        **kwargs: Any,
    ) -> tuple[ToolMapping, list[ToolMappingCandidate]]:
        """Try each candidate and return the best successful mapping plus all candidate results."""
        abstract_name = str(abstract_row["name"])
        candidate_results: list[ToolMappingCandidate] = []
        best_success: ToolMapping | None = None
        failure_reasons: list[str] = []

        for similarity, concrete_row in candidates:
            pairwise = self._run_pairwise_llm_call(abstract_row, concrete_row, similarity, **kwargs)
            candidate_results.append(pairwise)

            if pairwise.status == "failure":
                failure_reasons.append(
                    f"{pairwise.concrete_tool} (sim={pairwise.similarity:.3f}): {pairwise.error}"
                )
                continue

            candidate = ToolMapping.from_dict(
                {
                    "abstract_tool": pairwise.abstract_tool,
                    "concrete_tool": pairwise.concrete_tool,
                    "input_mapping": pairwise.input_mapping_code,
                    "output_mapping": pairwise.output_mapping_code,
                    "rationale": pairwise.rationale or "pairwise mapping succeeded",
                },
                similarity=similarity,
            )
            if best_success is None:
                best_success = candidate
            elif candidate.similarity > best_success.similarity:
                best_success = candidate
            elif candidate.similarity == best_success.similarity and candidate.concrete_tool < best_success.concrete_tool:
                best_success = candidate

        if best_success is None:
            reasons = "; ".join(failure_reasons) if failure_reasons else "no successful pairwise mapping"
            raise ValueError(f"unable to map abstract tool '{abstract_name}': {reasons}")

        return best_success, candidate_results

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    def generate(
        self,
        query: str,
        abstract_tools: ToolSet,
        concrete_tools: ToolSet,
        *,
        plan: DSLPlan | None = None,
        **kwargs: Any,
    ) -> ToolMappingSet:
        del query, plan  # unused; kept for API consistency

        abstract_rows = abstract_tools.to_dict()["tools"]
        concrete_rows = concrete_tools.to_dict()["tools"]

        if not abstract_rows:
            return ToolMappingSet.from_dict(
                {"mappings": [], "candidates": []},
                expected_abstract_tools=abstract_tools,
            )

        vectors = self._embed_tools(abstract_rows, concrete_rows)

        selected_mappings: list[ToolMapping] = []
        all_candidates: list[ToolMappingCandidate] = []

        for abstract_row in abstract_rows:
            abstract_name = str(abstract_row["name"])
            candidates = self._rank_candidates(
                abstract_name,
                vectors[abstract_name],
                concrete_rows,
                vectors,
            )
            mapping, candidate_results = self._map_one_abstract_tool(
                abstract_row, candidates, **kwargs
            )
            selected_mappings.append(mapping)
            all_candidates.extend(candidate_results)

        payload = {
            "mappings": [m.to_dict() for m in selected_mappings],
            "candidates": [c.to_dict() for c in all_candidates],
        }
        return ToolMappingSet.from_dict(payload, expected_abstract_tools=abstract_tools)
