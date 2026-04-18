from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

import pytest

from agent.abstract_concrete_mapping import ToolMapper, ToolMappingSet
from agent.abstract_tools import ToolSet


@dataclass
class _QueuedModel:
    responses: list[str] = field(default_factory=list)

    def generate(self, prompt: str, **kwargs: Any) -> str:
        del prompt, kwargs
        if not self.responses:
            raise AssertionError("unexpected model call")
        return self.responses.pop(0)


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
        query="unused for pairwise mapper",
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
        query="unused",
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
            query="unused",
            abstract_tools=_abstract_tools(),
            concrete_tools=_concrete_tools(),
        )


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
    with pytest.raises(ValueError, match="unable to map abstract tool"):
        mapper.generate(
            query="unused",
            abstract_tools=_abstract_tools(),
            concrete_tools=_concrete_tools(),
        )
