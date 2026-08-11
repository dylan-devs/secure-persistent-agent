from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

import pytest

from agent.abstract_concrete_mapping import ToolMapper, ToolMappingSet
from agent.abstract_tools import ToolSet
from agent.errors import AgentToolMappingError, NoMappingCandidatesError, NoSuccessfulToolMappingError


def _tool_row(name: str) -> dict[str, Any]:
    return {
        "name": name,
        "description": f"Description for {name}",
        "input_schema": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
            "additionalProperties": False,
        },
        "output_schema": {
            "type": "object",
            "properties": {"profile_text": {"type": "string"}},
            "required": ["profile_text"],
            "additionalProperties": False,
        },
    }


def _concrete_tools_two() -> ToolSet:
    return ToolSet.from_dict(
        {
            "tools": [
                _tool_row("fetch_a"),
                _tool_row("fetch_z"),
            ]
        }
    )


@dataclass
class _QueuedModel:
    responses: list[str] = field(default_factory=list)

    def generate(self, prompt: str, **kwargs: Any) -> str:
        del prompt, kwargs
        if not self.responses:
            raise AssertionError("unexpected model call")
        return self.responses.pop(0)


@dataclass
class _CaptureDeveloperPrompt:
    """Records ``developer_prompt`` from the last ``model.generate`` call."""

    last_developer: str = ""

    def generate(self, prompt: str, **kwargs: Any) -> str:
        self.last_developer = str(kwargs.get("developer_prompt", prompt))
        return json.dumps(
            {
                "abstract_tool": "lookup_profile",
                "concrete_tool": "fetch_profile",
                "status": "failure",
                "rationale": "",
                "error": "stop",
                "input_mapping": "",
                "output_mapping": "",
            }
        )


@dataclass
class _FakeEmbeddingModel:
    vectors: list[list[float]] = field(default_factory=list)

    def embed(self, texts: list[str], **kwargs: Any) -> list[list[float]]:
        del kwargs
        if len(texts) != len(self.vectors):
            raise AssertionError("unexpected number of texts for embedding")
        return self.vectors


def _abstract_tools() -> ToolSet:
    return ToolSet.from_dict(
        {
            "tools": [
                {
                    "name": "lookup_profile",
                    "description": "Lookup user profile summary",
                    "input_schema": {
                        "type": "object",
                        "properties": {"person_name": {"type": "string"}},
                        "required": ["person_name"],
                        "additionalProperties": False,
                    },
                    "output_schema": {
                        "type": "object",
                        "properties": {"full_name": {"type": "string"}},
                        "required": ["full_name"],
                        "additionalProperties": False,
                    },
                }
            ]
        }
    )


def _concrete_tools() -> ToolSet:
    return ToolSet.from_dict(
        {
            "tools": [
                {
                    "name": "fetch_profile",
                    "description": "Fetch profile text for a user",
                    "input_schema": {
                        "type": "object",
                        "properties": {"query": {"type": "string"}},
                        "required": ["query"],
                        "additionalProperties": False,
                    },
                    "output_schema": {
                        "type": "object",
                        "properties": {"profile_text": {"type": "string"}},
                        "required": ["profile_text"],
                        "additionalProperties": False,
                    },
                }
            ]
        }
    )


def test_tool_mapper_pairwise_success_and_runtime_registry() -> None:
    model = _QueuedModel(
        responses=[
            json.dumps(
                {
                    "abstract_tool": "lookup_profile",
                    "concrete_tool": "fetch_profile",
                    "status": "success",
                    "input_mapping": "def input_mapping(person_name):\n    return {'query': person_name}\n",
                    "output_mapping": "def output_mapping(result):\n    return {'full_name': result['profile_text']}\n",
                    "rationale": "same capability",
                }
            )
        ]
    )
    embedding_model = _FakeEmbeddingModel(vectors=[[1.0, 0.0], [1.0, 0.0]])
    mapper = ToolMapper(
        model=model,
        embedding_model=embedding_model,
        similarity_threshold=0.0,
        max_candidates_per_abstract=1,
    )
    mapping_set = mapper.generate(
        abstract_tools=_abstract_tools(),
        concrete_tools=_concrete_tools(),
    )
    runtime_registry = mapping_set.as_runtime_registry()
    assert runtime_registry["lookup_profile"]["concrete_tool"] == "fetch_profile"
    assert "def input_mapping" in runtime_registry["lookup_profile"]["input_mapping"]
    assert "abstract_input_schema" not in runtime_registry["lookup_profile"]
    assert "abstract_output_schema" not in runtime_registry["lookup_profile"]
    assert mapping_set.candidates[0].status == "success"
    assert mapping_set.mappings[0].similarity == pytest.approx(1.0)
    assert mapping_set.candidates[0].similarity == pytest.approx(1.0)


def test_tool_mapper_text_includes_schema_hints_and_is_capped() -> None:
    mapper = ToolMapper(
        model=_QueuedModel(),
        embedding_model=_FakeEmbeddingModel(),
        max_tool_text_chars=120,
    )
    text = mapper._tool_text(
        {
            "name": "search_calendar_events",
            "description": "Search calendar events by title or attendee.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "attendee_email": {
                        "type": "string",
                        "description": "Email address to search for.",
                    },
                    "query": {"type": "string", "description": "Event title search text."},
                },
                "required": ["query"],
            },
            "output_schema": {
                "type": "object",
                "properties": {"events": {"type": "array", "description": "Matching events."}},
                "required": ["events"],
            },
        }
    )

    assert len(text) <= 120
    assert "Tool: search_calendar_events" in text
    assert "input_fields=" in text
    assert "attendee_email:string" in text


def test_tool_mapper_generate_can_limit_to_requested_abstract_tools() -> None:
    abstract_tools = ToolSet.from_dict(
        {
            "tools": [
                _tool_row("use_me"),
                _tool_row("unused"),
            ]
        }
    )
    model = _QueuedModel(
        responses=[
            json.dumps(
                {
                    "abstract_tool": "use_me",
                    "concrete_tool": "fetch_a",
                    "status": "success",
                    "input_mapping": "def input_mapping(query):\n    return {'query': query}\n",
                    "output_mapping": "def output_mapping(result):\n    return {'profile_text': result['profile_text']}\n",
                    "rationale": "same capability",
                }
            )
        ]
    )
    mapper = ToolMapper(
        model=model,
        embedding_model=_FakeEmbeddingModel(vectors=[[1.0, 0.0], [1.0, 0.0], [0.0, 1.0]]),
        similarity_threshold=0.0,
        max_candidates_per_abstract=1,
    )

    mapping_set = mapper.generate(
        abstract_tools=abstract_tools,
        concrete_tools=_concrete_tools_two(),
        abstract_tool_names={"use_me"},
    )

    assert [mapping.abstract_tool for mapping in mapping_set.mappings] == ["use_me"]


def test_tool_mapper_rejects_abstract_name_not_in_palette() -> None:
    model = _QueuedModel(responses=[])
    mapper = ToolMapper(
        model=model,
        embedding_model=_FakeEmbeddingModel(vectors=[]),
    )
    with pytest.raises(AgentToolMappingError) as excinfo:
        mapper.generate(
            abstract_tools=_abstract_tools(),
            concrete_tools=_concrete_tools(),
            abstract_tool_names={"not_in_palette"},
        )
    assert excinfo.value.abstract_tool_name == "not_in_palette"
    assert excinfo.value.candidate_count == 0


def test_tool_mapper_empty_name_set_maps_nothing() -> None:
    mapping_set = ToolMapper(
        model=_QueuedModel(responses=[]),
        embedding_model=_FakeEmbeddingModel(vectors=[]),
    ).generate(
        abstract_tools=_abstract_tools(),
        concrete_tools=_concrete_tools(),
        abstract_tool_names=set(),
    )
    assert mapping_set.mappings == []
    assert mapping_set.candidates == []


def test_tool_mapping_set_roundtrip_preserves_similarity() -> None:
    model = _QueuedModel(
        responses=[
            json.dumps(
                {
                    "abstract_tool": "lookup_profile",
                    "concrete_tool": "fetch_profile",
                    "status": "success",
                    "input_mapping": "def input_mapping(person_name):\n    return {'query': person_name}\n",
                    "output_mapping": "def output_mapping(result):\n    return {'full_name': result['profile_text']}\n",
                    "rationale": "same capability",
                }
            )
        ]
    )
    embedding_model = _FakeEmbeddingModel(vectors=[[1.0, 0.0], [1.0, 0.0]])
    mapper = ToolMapper(
        model=model,
        embedding_model=embedding_model,
        similarity_threshold=0.0,
        max_candidates_per_abstract=1,
    )
    original = mapper.generate(
        abstract_tools=_abstract_tools(),
        concrete_tools=_concrete_tools(),
    )
    restored = ToolMappingSet.from_dict(
        original.to_dict(),
        expected_abstract_tools=_abstract_tools(),
    )
    assert restored.mappings[0].similarity == pytest.approx(1.0)
    assert restored.candidates[0].similarity == pytest.approx(1.0)


def test_tool_mapper_rejects_zero_norm_embeddings() -> None:
    model = _QueuedModel(responses=[])
    embedding_model = _FakeEmbeddingModel(vectors=[[0.0, 0.0], [1.0, 0.0]])
    mapper = ToolMapper(
        model=model,
        embedding_model=embedding_model,
        similarity_threshold=0.0,
        max_candidates_per_abstract=1,
    )
    with pytest.raises(ValueError, match="zero-norm vector"):
        mapper.generate(
            abstract_tools=_abstract_tools(),
            concrete_tools=_concrete_tools(),
        )


def test_tool_mapper_raises_typed_error_when_no_candidates_pass_threshold() -> None:
    model = _QueuedModel(responses=[])
    embedding_model = _FakeEmbeddingModel(vectors=[[1.0, 0.0], [0.0, 1.0]])
    mapper = ToolMapper(
        model=model,
        embedding_model=embedding_model,
        similarity_threshold=0.5,
        max_candidates_per_abstract=1,
    )
    with pytest.raises(NoMappingCandidatesError) as excinfo:
        mapper.generate(
            abstract_tools=_abstract_tools(),
            concrete_tools=_concrete_tools(),
        )

    assert excinfo.value.abstract_tool_name == "lookup_profile"
    assert excinfo.value.similarity_threshold == pytest.approx(0.5)
    assert excinfo.value.candidate_count == 0
    assert excinfo.value.concrete_tool_count == 1
    assert excinfo.value.to_dict()["similarity_threshold"] == pytest.approx(0.5)


def test_tool_mapper_hard_fails_when_pairwise_mapping_fails() -> None:
    model = _QueuedModel(
        responses=[
            json.dumps(
                {
                    "abstract_tool": "lookup_profile",
                    "concrete_tool": "fetch_profile",
                    "status": "failure",
                    "rationale": "cannot support needed shape",
                    "error": "missing capability",
                }
            )
        ]
    )
    embedding_model = _FakeEmbeddingModel(vectors=[[1.0, 0.0], [1.0, 0.0]])
    mapper = ToolMapper(
        model=model,
        embedding_model=embedding_model,
        similarity_threshold=0.0,
        max_candidates_per_abstract=1,
    )
    with pytest.raises(NoSuccessfulToolMappingError, match="unable to map abstract tool") as excinfo:
        mapper.generate(
            abstract_tools=_abstract_tools(),
            concrete_tools=_concrete_tools(),
        )

    assert excinfo.value.abstract_tool_name == "lookup_profile"
    assert excinfo.value.candidate_count == 1
    assert excinfo.value.candidate_errors == ["fetch_profile (sim=1.000): missing capability"]
    assert excinfo.value.candidates[0]["status"] == "failure"


def test_run_pairwise_llm_call_invalid_json_returns_failure_candidate() -> None:
    model = _QueuedModel(responses=["not valid json {"])
    mapper = ToolMapper(
        model=model,
        embedding_model=_FakeEmbeddingModel(vectors=[[1.0, 0.0], [1.0, 0.0]]),
        similarity_threshold=0.0,
    )
    abstract_row = {"name": "lookup_profile"}
    concrete_row = {"name": "fetch_profile"}
    result = mapper._run_pairwise_llm_call(abstract_row, concrete_row, 0.85, temperature=0.0)
    assert result.status == "failure"
    assert result.abstract_tool == "lookup_profile"
    assert result.concrete_tool == "fetch_profile"
    assert result.similarity == pytest.approx(0.85)
    assert "invalid" in result.error.lower()
    assert "pairwise" in result.error.lower()


def test_run_pairwise_llm_call_includes_mapper_context_in_developer_prompt() -> None:
    model = _CaptureDeveloperPrompt()
    mapper = ToolMapper(
        model=model,
        embedding_model=_FakeEmbeddingModel(vectors=[[1.0, 0.0], [1.0, 0.0]]),
    )
    abstract_row = _abstract_tools().to_dict()["tools"][0]
    concrete_row = _concrete_tools().to_dict()["tools"][0]
    ctx = "Tools and data are confined to the EU region for this run."
    mapper._run_pairwise_llm_call(
        abstract_row, concrete_row, 0.5, mapper_context=ctx
    )
    assert ctx in model.last_developer


def test_tool_mapper_recovers_after_invalid_json_on_first_candidate() -> None:
    good = json.dumps(
        {
            "abstract_tool": "lookup_profile",
            "concrete_tool": "fetch_z",
            "status": "success",
            "input_mapping": "def input_mapping(person_name):\n    return {'query': person_name}\n",
            "output_mapping": "def output_mapping(result):\n    return {'full_name': result['profile_text']}\n",
            "rationale": "match",
        }
    )
    model = _QueuedModel(
        responses=[
            "this is not valid json",
            good,
        ]
    )
    # Abstract + fetch_a + fetch_z — identical vectors so both candidates tie at 1.0; name order tries fetch_a first.
    embedding_model = _FakeEmbeddingModel(vectors=[[1.0, 0.0], [1.0, 0.0], [1.0, 0.0]])
    mapper = ToolMapper(
        model=model,
        embedding_model=embedding_model,
        similarity_threshold=0.0,
        max_candidates_per_abstract=2,
    )
    mapping_set = mapper.generate(
        abstract_tools=_abstract_tools(),
        concrete_tools=_concrete_tools_two(),
    )
    assert mapping_set.mappings[0].concrete_tool == "fetch_z"
    assert len(mapping_set.candidates) == 2
    assert mapping_set.candidates[0].status == "failure"
    assert mapping_set.candidates[0].concrete_tool == "fetch_a"
    assert "invalid" in mapping_set.candidates[0].error.lower()
    assert mapping_set.candidates[1].status == "success"
    assert mapping_set.candidates[1].concrete_tool == "fetch_z"
