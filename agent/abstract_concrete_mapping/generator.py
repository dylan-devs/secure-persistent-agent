from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Any

from agent.abstract_tools import ToolSet
from agent.errors import AgentToolMappingError, NoMappingCandidatesError, NoSuccessfulToolMappingError
from agent.generators import SupportsEmbed, SupportsGenerate
from agent.utils import parse_json_response
from dsl.types import DSLPlan

from .models import ToolMapping, ToolMappingCandidate, ToolMappingSet

from .prompts import tool_mapper_prompt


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
    similarity_threshold: float = 0.6
    max_candidates_per_abstract: int = 3
    max_tool_text_chars: int = 1200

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
        parts = [
            f"Tool: {name}",
            description,
            self._schema_summary("input", tool_row.get("input_schema")),
            self._schema_summary("output", tool_row.get("output_schema")),
        ]
        text = "\n".join(p for p in parts if p).strip()
        if len(text) > self.max_tool_text_chars:
            return text[: self.max_tool_text_chars].rstrip()
        return text if text else name

    def _schema_summary(self, label: str, schema: Any) -> str:
        """Return a compact deterministic schema hint for embedding search."""
        if not isinstance(schema, dict):
            return ""
        properties = schema.get("properties")
        if not isinstance(properties, dict):
            properties = {}
        required = schema.get("required")
        if not isinstance(required, list):
            required = []

        field_parts: list[str] = []
        for field_name in sorted(str(key) for key in properties):
            raw_field = properties.get(field_name)
            field_type = ""
            description = ""
            if isinstance(raw_field, dict):
                raw_type = raw_field.get("type")
                if isinstance(raw_type, list):
                    field_type = "|".join(str(item) for item in raw_type)
                elif raw_type is not None:
                    field_type = str(raw_type)
                description = str(raw_field.get("description", "")).strip()
            field = f"{field_name}:{field_type or 'any'}"
            if description:
                field = f"{field} ({description})"
            field_parts.append(field)

        bits = [f"{label}_fields={', '.join(field_parts) if field_parts else 'none'}"]
        if required:
            bits.append(f"{label}_required={', '.join(sorted(str(item) for item in required))}")
        return "; ".join(bits)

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
        scored: list[tuple[float, dict[str, Any]]] = []
        for row in concrete_rows:
            similarity = self._cosine_similarity(abstract_vec, vectors[str(row["name"])])
            if similarity >= self.similarity_threshold:
                scored.append((similarity, row))
        scored.sort(key=lambda item: (-item[0], str(item[1]["name"])))
        candidates = scored[: self.max_candidates_per_abstract]

        if not candidates:
            raise NoMappingCandidatesError(
                abstract_tool_name=abstract_name,
                similarity_threshold=self.similarity_threshold,
                concrete_tool_count=len(concrete_rows),
            )

        return candidates

    # ------------------------------------------------------------------
    # Stage 2 – single pairwise LLM call
    # ------------------------------------------------------------------


    def _build_prompts(
        self,
        abstract_tool: dict[str, Any],
        concrete_row: dict[str, Any],
        *,
        mapper_context: str | None = None,
    ) -> tuple[str, str]:
        developer_prompt = tool_mapper_prompt(abstract_tool, mapper_context=mapper_context)
        user_prompt = f"""## Concrete tool candidate:
{json.dumps(concrete_row, indent=2)}"""
        return developer_prompt, user_prompt

    def _run_pairwise_llm_call(
        self,
        abstract_row: dict[str, Any],
        concrete_row: dict[str, Any],
        similarity: float,
        *,
        mapper_context: str | None = None,
        **llm_kwargs: Any,
    ) -> ToolMappingCandidate:
        """Ask the LLM whether this abstract/concrete pair is compatible.

        ``llm_kwargs`` are passed through to ``model.generate`` only (e.g. max_tokens, temperature).
        """
        effective_ctx: str | None = None
        if isinstance(mapper_context, str) and mapper_context.strip():
            effective_ctx = mapper_context.strip()
        developer_prompt, user_prompt = self._build_prompts(
            abstract_row, concrete_row, mapper_context=effective_ctx
        )
        raw_response = self.model.generate(
            developer_prompt,
            developer_prompt=developer_prompt,
            user_prompt=user_prompt,
            **llm_kwargs,
        )
        abstract_name = str(abstract_row["name"])
        concrete_name = str(concrete_row["name"])
        try:
            parsed = parse_json_response(raw_response)
            parsed.setdefault("abstract_tool", abstract_name)
            parsed.setdefault("concrete_tool", concrete_name)
            return ToolMappingCandidate.from_dict(parsed, similarity=similarity)
        except ValueError as exc:
            snippet = (raw_response or "")[:200].replace("\n", " ")
            return ToolMappingCandidate(
                abstract_tool=abstract_name,
                concrete_tool=concrete_name,
                similarity=similarity,
                status="failure",
                input_mapping_code="",
                output_mapping_code="",
                rationale="",
                error=f"invalid pairwise mapping model output: {exc} (raw head: {snippet!r})",
            )

    # ------------------------------------------------------------------
    # Stage 2 – map one abstract tool across all its candidates
    # ------------------------------------------------------------------

    def _map_one_abstract_tool(
        self,
        abstract_row: dict[str, Any],
        candidates: list[tuple[float, dict[str, Any]]],
        *,
        mapper_context: str | None = None,
        **llm_kwargs: Any,
    ) -> tuple[ToolMapping, list[ToolMappingCandidate]]:
        """Try each candidate and return the best successful mapping plus all candidate results."""
        abstract_name = str(abstract_row["name"])
        candidate_results: list[ToolMappingCandidate] = []
        best_success: ToolMapping | None = None
        failure_reasons: list[str] = []

        for similarity, concrete_row in candidates:
            pairwise = self._run_pairwise_llm_call(
                abstract_row, concrete_row, similarity, mapper_context=mapper_context, **llm_kwargs
            )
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
            raise NoSuccessfulToolMappingError(
                f"unable to map abstract tool '{abstract_name}': {reasons}",
                abstract_tool_name=abstract_name,
                candidate_count=len(candidates),
                candidate_errors=failure_reasons,
                candidates=[candidate.to_dict() for candidate in candidate_results],
            )

        return best_success, candidate_results

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    def generate(
        self,
        abstract_tools: ToolSet,
        concrete_tools: ToolSet,
        abstract_tool_names: set[str] | None = None,
        *,
        mapper_context: str | None = None,
        **llm_kwargs: Any,
    ) -> ToolMappingSet:
        abstract_rows = abstract_tools.to_dict()["tools"]
        if abstract_tool_names is not None:
            requested = {str(name).strip() for name in abstract_tool_names if str(name).strip()}
            palette_names = {str(row.get("name", "")).strip() for row in abstract_rows if str(row.get("name", "")).strip()}
            missing = sorted(requested - palette_names)
            if missing:
                name = missing[0]
                raise AgentToolMappingError(
                    f"unknown abstract tool '{name}' referenced by the plan (not present in the abstract tool palette)",
                    abstract_tool_name=name,
                    candidate_count=0,
                )
            if not requested:
                empty = ToolSet(tools=[])
                return ToolMappingSet.from_dict(
                    {"mappings": [], "candidates": []},
                    expected_abstract_tools=empty,
                )
            abstract_rows = [row for row in abstract_rows if str(row.get("name", "")).strip() in requested]
            abstract_tools = ToolSet.from_dict({"tools": abstract_rows})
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
                abstract_row, candidates, mapper_context=mapper_context, **llm_kwargs
            )
            selected_mappings.append(mapping)
            all_candidates.extend(candidate_results)

        payload = {
            "mappings": [m.to_dict() for m in selected_mappings],
            "candidates": [c.to_dict() for c in all_candidates],
        }
        return ToolMappingSet.from_dict(payload, expected_abstract_tools=abstract_tools)
