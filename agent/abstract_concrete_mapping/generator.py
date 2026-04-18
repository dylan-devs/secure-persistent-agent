from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Any

from agent.abstract_tools import AbstractToolSet
from agent.generators import SupportsEmbed, SupportsGenerate
from agent.planner import DSLPlan

from .models import ConcreteToolSet, ToolMapping, ToolMappingCandidate, ToolMappingSet


@dataclass
class ToolMapper:
    """Embedding-filtered, pairwise LLM mapper from abstract to concrete tools.

    Stage 1 embeds each tool's name and description and ranks concrete tools by cosine
    similarity to reduce LLM pairwise calls. Stage 2 runs the LLM on the top candidates
    with full tool JSON including complete schemas.
    """

    model: SupportsGenerate
    embedding_model: SupportsEmbed
    similarity_threshold: float = 0.5
    max_candidates_per_abstract: int = 4

    def _normalize_vector(self, values: list[float]) -> list[float]:
        length = math.sqrt(sum(value * value for value in values))
        if length <= 0.0:
            return []
        return [value / length for value in values]

    def _cosine_similarity(self, left: list[float], right: list[float]) -> float:
        if not left or not right:
            raise ValueError("cosine similarity requires non-empty normalized vectors")
        if len(left) != len(right):
            raise ValueError("embedding dimensions do not match")
        return sum(left[idx] * right[idx] for idx in range(len(left)))

    def _similarity_text(self, tool_row: dict[str, Any]) -> str:
        name = str(tool_row.get("name", "")).strip()
        description = str(tool_row.get("description", "")).strip()
        lines = [f"Tool: {name}".strip(), description]
        text = "\n".join(line for line in lines if line).strip()
        return text if text else name

    def _similarity_score(self, abstract_vec: list[float], concrete_vec: list[float]) -> float:
        return self._cosine_similarity(abstract_vec, concrete_vec)

    def _pairwise_prompt(
        self,
        abstract_tool: dict[str, Any],
        concrete_tool: dict[str, Any],
    ) -> str:
        abstract_json = json.dumps(abstract_tool, indent=2)
        concrete_json = json.dumps(concrete_tool, indent=2)

        return f"""Role: You are a secure pairwise abstract-to-concrete tool mapper.
Task: Decide if the concrete tool can implement the abstract tool. If yes, emit executable mapping functions.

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

Strict rules:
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
{abstract_json}

Concrete tool:
{concrete_json}
"""

    def _parse_response_json(self, raw_response: str) -> dict[str, Any]:
        cleaned = raw_response.strip()
        if not cleaned:
            raise ValueError("model returned an empty response")

        if cleaned.startswith("```"):
            lines = cleaned.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            cleaned = "\n".join(lines).strip()
            if cleaned.lower().startswith("json"):
                cleaned = cleaned[4:].strip()

        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise ValueError("model response is not valid JSON") from exc

        if not isinstance(data, dict):
            raise ValueError("model response JSON must be an object")
        return data

    def generate(
        self,
        query: str,
        abstract_tools: AbstractToolSet,
        concrete_tools: ConcreteToolSet,
        *,
        plan: DSLPlan | None = None,
        **kwargs: Any,
    ) -> ToolMappingSet:
        del query, plan
        concrete_rows = concrete_tools.to_dict()["tools"]
        abstract_rows = abstract_tools.to_dict()["tools"]
        if not abstract_rows:
            return ToolMappingSet.from_dict(
                {"mappings": [], "candidates": []},
                expected_abstract_tools=abstract_tools,
            )
        schema_by_abstract = {row["name"]: row for row in abstract_rows}
        embedding_vectors_by_name: dict[str, list[float]] = {}

        similarity_texts = [self._similarity_text(row) for row in [*abstract_rows, *concrete_rows]]
        vectors = self.embedding_model.embed(similarity_texts)
        if len(vectors) != len(similarity_texts):
            raise ValueError("embedding model returned an unexpected number of vectors")
        for row, vector in zip([*abstract_rows, *concrete_rows], vectors):
            vector_list = [float(value) for value in vector]
            embedding_vectors_by_name[str(row["name"])] = self._normalize_vector(vector_list)

        degenerate = sorted(name for name, vec in embedding_vectors_by_name.items() if not vec)
        if degenerate:
            raise ValueError(
                "embedding model returned a zero-norm vector for tool(s): "
                + ", ".join(degenerate)
                + ". Cosine similarity is undefined; fix the embedding response or model "
                "before using the candidate prefilter."
            )

        selected: list[ToolMapping] = []
        candidate_results: list[ToolMappingCandidate] = []

        for abstract_row in abstract_rows:
            abstract_name = str(abstract_row["name"])
            scored: list[tuple[float, dict[str, Any]]] = []
            for concrete_row in concrete_rows:
                score = self._similarity_score(
                    embedding_vectors_by_name.get(abstract_name, []),
                    embedding_vectors_by_name.get(str(concrete_row["name"]), []),
                )
                if score >= self.similarity_threshold:
                    scored.append((score, concrete_row))

            scored.sort(key=lambda item: (-item[0], str(item[1]["name"])))
            candidates = scored[: self.max_candidates_per_abstract]
            if not candidates:
                raise ValueError(
                    f"unable to map abstract tool '{abstract_name}': no concrete candidates passed "
                    f"similarity threshold {self.similarity_threshold}"
                )

            best_success: ToolMapping | None = None
            failure_reasons: list[str] = []
            for similarity, concrete_row in candidates:
                prompt = self._pairwise_prompt(
                    abstract_tool=abstract_row,
                    concrete_tool=concrete_row,
                )
                raw_response = self.model.generate(prompt, **kwargs)
                parsed = self._parse_response_json(raw_response)
                parsed.setdefault("abstract_tool", abstract_name)
                parsed.setdefault("concrete_tool", str(concrete_row["name"]))

                pairwise = ToolMappingCandidate.from_dict(parsed, similarity=similarity)
                candidate_results.append(pairwise)
                if pairwise.status == "failure":
                    failure_reasons.append(
                        f"{pairwise.concrete_tool} (sim={pairwise.similarity:.3f}): {pairwise.error}"
                    )
                    continue

                abstract_schema = schema_by_abstract[abstract_name]
                candidate = ToolMapping.from_dict(
                    {
                        "abstract_tool": pairwise.abstract_tool,
                        "concrete_tool": pairwise.concrete_tool,
                        "input_mapping": pairwise.input_mapping_code,
                        "output_mapping": pairwise.output_mapping_code,
                        "rationale": pairwise.rationale or "pairwise mapping succeeded",
                    },
                    similarity=similarity,
                    abstract_input_schema=abstract_schema["input_schema"],
                    abstract_output_schema=abstract_schema["output_schema"],
                )
                if best_success is None:
                    best_success = candidate
                    continue
                if candidate.similarity > best_success.similarity:
                    best_success = candidate
                    continue
                if candidate.similarity == best_success.similarity and candidate.concrete_tool < best_success.concrete_tool:
                    best_success = candidate

            if best_success is None:
                reasons = "; ".join(failure_reasons) if failure_reasons else "no successful pairwise mapping"
                raise ValueError(f"unable to map abstract tool '{abstract_name}': {reasons}")
            selected.append(best_success)

        payload = {
            "mappings": [mapping.to_dict() for mapping in selected],
            "candidates": [row.to_dict() for row in candidate_results],
        }
        return ToolMappingSet.from_dict(payload, expected_abstract_tools=abstract_tools)
