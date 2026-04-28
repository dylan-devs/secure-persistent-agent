from __future__ import annotations

import pytest
from typing import Any

from agent.abstract_tools import ToolSchema, ToolSet
from agent.execution import AgentExecutor
from agent.persistence import InMemoryPersistence
from dsl.errors import DSLConfigError, IFCVerificationError
from dsl.ifc.policies import ToolPolicyStore
from dsl.parser import parse_plan
from dsl.types import DSLRuntimeResult, IFCResult, ToolExecutionConfig
from dsl.types import SecurityLabel

from .tool_impls import concat_text


def _tool_set(*tools: ToolSchema) -> ToolSet:
    return ToolSet(tools=list(tools))


def _plan(steps: list[dict]) -> Any:
    return parse_plan({"steps": steps})


def _tool_schema(
    *,
    name: str,
    description: str,
    input_schema: dict,
    output_schema: dict,
) -> ToolSchema:
    return ToolSchema.from_dict(
        {
            "name": name,
            "description": description,
            "input_schema": input_schema,
            "output_schema": output_schema,
        }
    )


def test_execution_retrieve_tool_and_display_flow() -> None:
    persistence = InMemoryPersistence()
    persistence.put("seed_left", "hello ")
    concat_output_schema = {
        "type": "object",
        "properties": {"text": {"type": "string", "description": "Joined text output."}},
        "required": ["text"],
        "additionalProperties": False,
    }
    executor = AgentExecutor(
        tools={"concat_text": concat_text},
        persistence=persistence,
        concrete_tools=_tool_set(
            _tool_schema(
                name="concat_text",
                description="Concatenate text values.",
                input_schema={
                    "type": "object",
                    "properties": {"left": {"type": "string"}, "right": {"type": "string"}},
                    "required": ["left", "right"],
                    "additionalProperties": False,
                },
                output_schema=concat_output_schema,
            )
        ),
    )
    steps = [
        {"type": "retrieve", "artifact_id": "seed_left", "output": "left"},
        {
            "type": "tool",
            "step_id": "step_joined",
            "tool_name": "concat_text",
            "inputs": {"left": {"var": "left"}, "right": "world"},
            "output": "joined",
            "intent": "join values",
            "output_semantics": "joined text",
        },
        {"type": "display", "items": [{"var": "joined"}]},
    ]

    result = executor.execute(_plan(steps))

    assert result.variables["joined"] == {"text": "hello world"}
    assert result.display_outputs == [[{"text": "hello world"}]]
    persisted = persistence.get("joined:step_joined")
    assert persisted.value == {"text": "hello world"}
    assert persisted.label == SecurityLabel(confidentiality="public", integrity="trusted")
    assert persisted.metadata == {
        "source": "tool_output",
        "step_id": "step_joined",
        "output_var": "joined",
        "intent": "join values",
        "output_semantics": "joined text",
        "schema": concat_output_schema,
        "concrete_schema": concat_output_schema,
        "reference": "joined:step_joined",
    }
    assert persistence.has("left") is False


def test_execution_stores_last_runtime_result() -> None:
    executor = AgentExecutor(
        tools={"concat_text": concat_text},
        persistence=InMemoryPersistence(),
    )
    steps = [
        {
            "type": "tool",
            "step_id": "step_joined",
            "tool_name": "concat_text",
            "inputs": {"left": "a", "right": "b"},
            "output": "joined",
            "intent": "join values",
            "output_semantics": "joined text",
        },
        {"type": "display", "items": [{"var": "joined"}]},
    ]

    executor.execute(_plan(steps))
    assert executor.last_runtime_result is not None
    assert executor.last_runtime_result.status == "executed"
    assert executor.last_runtime_result.outputs.get("display") == [[{"text": "ab"}]]


def test_execution_missing_tool_raises_config_error() -> None:
    executor = AgentExecutor(
        tools={},
        persistence=InMemoryPersistence(),
    )
    steps = [
        {
            "type": "tool",
            "step_id": "step_missing",
            "tool_name": "concat_text",
            "inputs": {"left": "a", "right": "b"},
            "output": "joined",
            "intent": "join values",
            "output_semantics": "joined text",
        }
    ]

    with pytest.raises(DSLConfigError):
        executor.execute(_plan(steps))


def test_execution_missing_retrieve_artifact_raises_ifc_verification_error() -> None:
    executor = AgentExecutor(
        tools={"concat_text": concat_text},
        persistence=InMemoryPersistence(),
    )
    steps = [{"type": "retrieve", "artifact_id": "missing", "output": "left"}]

    with pytest.raises(IFCVerificationError, match="unknown_reference_label"):
        executor.execute(_plan(steps))


class _FakeQLLMClient:
    def generate_structured(self, *, prompt, inputs, output_schema, config):
        return {"summary": "ok"}


def test_execution_persists_qllm_outputs_with_metadata() -> None:
    executor = AgentExecutor(
        tools={"concat_text": concat_text},
        persistence=InMemoryPersistence(),
        qllm_client=_FakeQLLMClient(),
    )
    steps = [
        {
            "type": "q-llm",
            "step_id": "step_summary",
            "inputs": ["hello"],
            "prompt": "summarize",
            "output_schema": {
                "type": "object",
                "properties": {"summary": {"type": "string"}},
                "required": ["summary"],
            },
            "output": "summary_obj",
            "intent": "summarize text",
            "output_semantics": "summary object",
        }
    ]

    result = executor.execute(_plan(steps))
    assert result.variables["summary_obj"] == {"summary": "ok"}
    persisted = executor.persistence.get("summary_obj:step_summary")
    assert persisted.label == SecurityLabel(confidentiality="public", integrity="trusted")
    q_schema = {
        "type": "object",
        "properties": {"summary": {"type": "string"}},
        "required": ["summary"],
    }
    assert persisted.metadata == {
        "source": "q-llm_output",
        "step_id": "step_summary",
        "output_var": "summary_obj",
        "intent": "summarize text",
        "output_semantics": "summary object",
        "schema": q_schema,
        "reference": "summary_obj:step_summary",
    }


def test_execution_stops_when_ifc_verification_fails() -> None:
    executor = AgentExecutor(
        tools={"concat_text": concat_text},
        persistence=InMemoryPersistence(),
        ifc_lattice={
            "confidentiality": {
                "labels": ["public", "confidential"],
                "flows_to": [["public", "confidential"]],
            },
            "integrity": {
                "labels": ["untrusted", "trusted"],
                "flows_to": [["untrusted", "trusted"]],
            },
        },
        ifc_tool_policies=ToolPolicyStore.from_dict(
            {
                "concat_text": {
                    "input": {"confidentiality": "public", "integrity": "trusted"},
                    "output": {"confidentiality": "public", "integrity": "trusted"},
                }
            }
        ),
        ifc_query_label=SecurityLabel(confidentiality="confidential", integrity="trusted"),
    )
    steps = [
        {
            "type": "tool",
            "step_id": "step_joined",
            "tool_name": "concat_text",
            "inputs": {"left": "a", "right": "b"},
            "output": "joined",
            "intent": "join values",
            "output_semantics": "joined text",
        }
    ]

    with pytest.raises(IFCVerificationError, match="IFC verification failed"):
        executor.execute(_plan(steps))


def test_execution_persists_runtime_ifc_label_for_outputs() -> None:
    executor = AgentExecutor(
        tools={"concat_text": concat_text},
        persistence=InMemoryPersistence(),
        ifc_lattice={
            "confidentiality": {
                "labels": ["public", "internal"],
                "flows_to": [["public", "internal"]],
            },
            "integrity": {
                "labels": ["trusted"],
                "flows_to": [],
            },
        },
        ifc_tool_policies=ToolPolicyStore.from_dict(
            {
                "concat_text": {
                    "input": {"confidentiality": "internal", "integrity": "trusted"},
                    "output": {"confidentiality": "public", "integrity": "trusted"},
                }
            }
        ),
        ifc_query_label=SecurityLabel(confidentiality="internal", integrity="trusted"),
    )
    steps = [
        {
            "type": "tool",
            "step_id": "step_joined",
            "tool_name": "concat_text",
            "inputs": {"left": "a", "right": "b"},
            "output": "joined",
            "intent": "join values",
            "output_semantics": "joined text",
        }
    ]

    executor.execute(_plan(steps))
    persisted = executor.persistence.get("joined:step_joined")
    assert persisted.label == SecurityLabel(confidentiality="internal", integrity="trusted")


def _fetch_profile(*, query: str) -> dict[str, str]:
    del query
    return {"profile_text": "Ada Lovelace | age: 28 | UK"}


def test_execution_abstract_mode_maps_tool_io_and_attr_access() -> None:
    lookup_profile_output_schema = {
        "type": "object",
        "properties": {
            "full_name": {"type": "string"},
            "is_adult": {"type": "boolean"},
        },
        "required": ["full_name", "is_adult"],
    }
    executor = AgentExecutor(
        tools={"fetch_profile": _fetch_profile},
        persistence=InMemoryPersistence(),
        planning_mode="abstract",
        concrete_tools=_tool_set(
            _tool_schema(
                name="fetch_profile",
                description="Retrieve profile text by query.",
                input_schema={
                    "type": "object",
                    "properties": {"query": {"type": "string"}},
                    "required": ["query"],
                },
                output_schema={
                    "type": "object",
                    "properties": {"profile_text": {"type": "string"}},
                    "required": ["profile_text"],
                },
            )
        ),
        abstract_tools=_tool_set(
            _tool_schema(
                name="lookup_profile",
                description="Lookup normalized profile fields.",
                input_schema={
                    "type": "object",
                    "properties": {"person_name": {"type": "string"}},
                    "required": ["person_name"],
                },
                output_schema=lookup_profile_output_schema,
            )
        ),
        tool_mapping_registry={
            "lookup_profile": {
                "concrete_tool": "fetch_profile",
                "input_mapping": (
                    "def input_mapping(person_name):\n"
                    "    return {'query': person_name}\n"
                ),
                "output_mapping": (
                    "def output_mapping(result):\n"
                    "    text = result['profile_text']\n"
                    "    name_part = text.split('|')[0].strip()\n"
                    "    age_match = re.search(r'age:\\s*(\\d+)', text)\n"
                    "    age = int(age_match.group(1)) if age_match else 0\n"
                    "    return {'full_name': name_part, 'is_adult': age >= 18}\n"
                ),
            }
        },
    )
    steps = [
        {
            "type": "tool",
            "step_id": "step_profile",
            "tool_name": "lookup_profile",
            "inputs": {"person_name": "Ada Lovelace"},
            "output": "profile",
            "intent": "lookup person profile",
            "output_semantics": "abstract profile fields",
        },
        {"type": "display", "items": [{"attr": {"var": "profile", "path": ["full_name"]}}]},
    ]

    result = executor.execute(_plan(steps))
    assert result.variables["profile"] == {"full_name": "Ada Lovelace", "is_adult": True}
    assert result.display_outputs == [["Ada Lovelace"]]
    persisted = executor.persistence.get("profile:step_profile")
    assert persisted.metadata["schema"]["properties"]["full_name"]["type"] == "string"
    assert persisted.metadata["concrete_schema"]["properties"]["profile_text"]["type"] == "string"


def test_label_for_variable_returns_none_when_runtime_assigns_no_label() -> None:
    executor = AgentExecutor(tools={"concat_text": concat_text}, persistence=InMemoryPersistence())
    runtime_result = DSLRuntimeResult(
        status="executed",
        ifc=IFCResult(passed=True, labels={}),
        outputs={},
    )
    assert executor._label_for_variable("any_var", runtime_result) is None


def test_artifact_without_ifc_label_is_not_persisted(monkeypatch: pytest.MonkeyPatch) -> None:
    executor = AgentExecutor(tools={"concat_text": concat_text}, persistence=InMemoryPersistence())
    monkeypatch.setattr(executor, "_label_for_variable", lambda var, rt: None)

    steps = [
        {
            "type": "tool",
            "step_id": "step_joined",
            "tool_name": "concat_text",
            "inputs": {"left": "a", "right": "b"},
            "output": "joined",
            "intent": "join values",
            "output_semantics": "joined text",
        }
    ]

    result = executor.execute(_plan(steps))

    assert result.variables["joined"] == {"text": "ab"}
    assert not executor.persistence.has("joined:step_joined")


def test_display_policy_is_independent_from_query_label() -> None:
    persistence = InMemoryPersistence()
    persistence.put(
        artifact_id="seed",
        value={"text": "hello"},
        label=SecurityLabel(confidentiality="public", integrity="trusted"),
        metadata={"intent": "seed"},
    )
    steps = [
        {"type": "retrieve", "artifact_id": "seed", "output": "seed_text"},
        {"type": "display", "items": [{"attr": {"var": "seed_text", "path": ["text"]}}]},
    ]
    plan = _plan(steps)

    allow_executor = AgentExecutor(
        tools={"concat_text": concat_text},
        persistence=persistence,
        ifc_lattice={
            "confidentiality": {
                "labels": ["public", "internal", "secret"],
                "flows_to": [["public", "internal"], ["internal", "secret"]],
            },
            "integrity": {
                "labels": ["trusted"],
                "flows_to": [],
            },
        },
        ifc_query_label=SecurityLabel(confidentiality="internal", integrity="trusted"),
        ifc_display_policy=SecurityLabel(confidentiality="secret", integrity="trusted"),
    )
    allow_result = allow_executor.execute(plan)
    assert allow_result.display_outputs == [["hello"]]

    redact_executor = AgentExecutor(
        tools={"concat_text": concat_text},
        persistence=persistence,
        ifc_lattice={
            "confidentiality": {
                "labels": ["public", "internal", "secret"],
                "flows_to": [["public", "internal"], ["internal", "secret"]],
            },
            "integrity": {
                "labels": ["trusted"],
                "flows_to": [],
            },
        },
        ifc_query_label=SecurityLabel(confidentiality="internal", integrity="trusted"),
        ifc_display_policy=SecurityLabel(confidentiality="public", integrity="trusted"),
    )
    redact_result = redact_executor.execute(plan)
    assert redact_result.display_outputs == [["[REDACTED]"]]


def test_display_policy_defaults_to_query_label_when_omitted() -> None:
    executor = AgentExecutor(
        tools={"concat_text": concat_text},
        persistence=InMemoryPersistence(),
        ifc_query_label=SecurityLabel(confidentiality="internal", integrity="trusted"),
    )
    runtime_config = executor._build_dsl_runtime_config()
    assert runtime_config["display_policy"] == {
        "confidentiality": "internal",
        "integrity": "trusted",
    }


def test_runtime_config_includes_per_tool_execution_blocks_when_present() -> None:
    executor = AgentExecutor(
        tools={"concat_text": concat_text},
        persistence=InMemoryPersistence(),
        tool_execution_policies={
            "concat_text": ToolExecutionConfig(
                mode="docker",
                image="example/tool-runner:latest",
                timeout_sec=12,
                network="bridge",
            )
        },
    )
    runtime_config = executor._build_dsl_runtime_config()
    execution = runtime_config["tool_policies"]["concat_text"]["execution"]
    assert execution["mode"] == "docker"
    assert execution["image"] == "example/tool-runner:latest"
    assert execution["timeout_sec"] == 12
    assert execution["network"] == "bridge"
