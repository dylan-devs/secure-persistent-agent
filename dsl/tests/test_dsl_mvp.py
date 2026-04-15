from __future__ import annotations

import pytest

from dsl.config import load_runtime_config
from dsl.errors import DSLConfigError, DSLValidationError
from dsl.runtime import DSLRuntime


class FakeQLLMClient:
    def generate_structured(self, *, prompt, inputs, output_schema, config):
        text = " ".join(str(item) for item in inputs)
        return {"summary": f"{prompt}: {text}".strip()}


def _base_config() -> dict:
    return {
        "lattice": {
            "confidentiality": {
                "public": ["public"],
                "internal": ["internal", "public"],
                "secret": ["secret", "internal", "public"],
            },
            "integrity": {
                "untrusted": ["untrusted"],
                "trusted": ["trusted", "untrusted"],
                "verified": ["verified", "trusted", "untrusted"],
            },
        },
        "tool_policies": {
            "concat_text": {
                "input": {"confidentiality": "internal", "integrity": "untrusted"},
                "output": {"confidentiality": "internal", "integrity": "trusted"},
            },
            "uppercase_text": {
                "input": {"confidentiality": "secret", "integrity": "untrusted"},
                "output": {"confidentiality": "secret", "integrity": "trusted"},
            },
        },
        "tool_registry": {
            "concat_text": "dsl.tool_impls:concat_text",
            "uppercase_text": "dsl.tool_impls:uppercase_text",
        },
        "quarantine_llm": {
            "provider": "fake",
            "model": "fake-model",
            "enforce_output_schema": True,
        },
        "references": {
            "artifact_a": {
                "value": {"left": "hello ", "right": "world"},
                "label": {"confidentiality": "public", "integrity": "trusted"},
                "abstract_metadata": {"intent": "seed"},
            }
        },
    }


def test_config_rejects_unknown_policy_label() -> None:
    config = _base_config()
    config["tool_policies"]["concat_text"]["input"]["confidentiality"] = "topsecret"
    with pytest.raises(DSLConfigError):
        load_runtime_config(config)


def test_validation_rejects_undefined_variable() -> None:
    runtime = DSLRuntime(qllm_client=FakeQLLMClient())
    plan = {
        "steps": [
            {
                "type": "tool",
                "tool_name": "concat_text",
                "inputs": {"left": {"var": "missing"}, "right": "x"},
                "output": "out",
                "intent": "join strings",
                "output_semantics": "joined text",
            }
        ]
    }
    with pytest.raises(DSLValidationError):
        runtime.run(
            config=_base_config(),
            plan=plan,
            query_label={"confidentiality": "public", "integrity": "trusted"},
        )


def test_ifc_failure_blocks_execution() -> None:
    runtime = DSLRuntime(qllm_client=FakeQLLMClient())
    config = _base_config()
    config["tool_policies"]["concat_text"]["input"]["confidentiality"] = "public"
    plan = {
        "steps": [
            {"type": "retrieve", "artifact_id": "artifact_a", "output": "seed"},
            {
                "type": "tool",
                "tool_name": "concat_text",
                "inputs": {"var": "seed"},
                "output": "joined",
                "intent": "build phrase",
                "output_semantics": "phrase value",
            },
            {"type": "display", "items": [{"var": "joined"}]},
        ]
    }
    result = runtime.run(
        config=config,
        plan=plan,
        query_label={"confidentiality": "internal", "integrity": "trusted"},
    )
    assert result.status == "ifc_failed"
    assert result.ifc.passed is False
    assert result.outputs == {}
    assert result.trace == []


def test_happy_path_executes_with_labels_and_outputs() -> None:
    runtime = DSLRuntime(qllm_client=FakeQLLMClient())
    plan = {
        "steps": [
            {"type": "retrieve", "artifact_id": "artifact_a", "output": "seed"},
            {
                "type": "tool",
                "tool_name": "concat_text",
                "inputs": {"var": "seed"},
                "output": "joined",
                "intent": "build phrase",
                "output_semantics": "phrase value",
            },
            {
                "type": "q-llm",
                "inputs": [{"var": "joined"}],
                "prompt": "summarize",
                "output_schema": {
                    "type": "object",
                    "properties": {"summary": {"type": "string"}},
                    "required": ["summary"],
                },
                "output": "summary",
                "intent": "create summary",
                "output_semantics": "summary for user",
            },
            {"type": "display", "items": [{"var": "summary"}]},
        ]
    }
    result = runtime.run(
        config=_base_config(),
        plan=plan,
        query_label={"confidentiality": "public", "integrity": "trusted"},
    )
    assert result.status == "executed"
    assert result.ifc.passed is True
    assert "summary" in result.outputs["variables"]
    assert len(result.outputs["display"]) == 1
    assert len(result.trace) >= 3
