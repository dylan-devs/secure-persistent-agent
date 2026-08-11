from __future__ import annotations

from dataclasses import asdict, is_dataclass
import json
import pytest

from dsl.errors import (
    AbstractToolInputSchemaError,
    AbstractToolOutputSchemaError,
    ConcreteToolInputSchemaError,
    ConcreteToolOutputSchemaError,
    IFCVerificationError,
    DSLValidationError,
    QLLMExecutionError,
    ToolExecutionError,
    ToolMappingInputError,
    ToolMappingOutputError,
)
from dsl.runtime import DSLRuntime
from dsl.types import DEFAULT_DOCKER_TOOL_IMAGE, SecurityLabel
from dsl.tests.helpers import (
    make_config,
    make_linear_lattice,
    make_non_linear_confidentiality_lattice,
    plan_concat_with_qllm_and_display,
    plan_uppercase_display,
)


def _to_printable(value):
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, dict):
        return {key: _to_printable(nested) for key, nested in value.items()}
    if isinstance(value, list):
        return [_to_printable(item) for item in value]
    return value


def _pretty_print(label: str, value) -> None:
    print(f"\n{label}:")
    print(json.dumps(_to_printable(value), indent=2, sort_keys=True))


def test_validation_rejects_undefined_variable(runtime: DSLRuntime) -> None:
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
            config=make_config(),
            plan=plan,
            query_label=SecurityLabel(confidentiality="public", integrity="trusted"),
        )


def test_ifc_failure_blocks_execution(runtime: DSLRuntime) -> None:
    config = make_config()
    config["tool_policies"]["concat_text"]["input"]["confidentiality"] = "public"
    with pytest.raises(IFCVerificationError) as exc_info:
        runtime.run(
            config=config,
            plan=plan_concat_with_qllm_and_display(),
            query_label=SecurityLabel(confidentiality="internal", integrity="trusted"),
        )
    assert "IFC verification failed" in str(exc_info.value)
    assert exc_info.value.violations


@pytest.mark.parametrize(
    ("lattice", "plan", "display_output"),
    [
        (make_linear_lattice(), plan_concat_with_qllm_and_display(), [[{"summary": "summarize: {'text': 'hello world'}"}]]),
        (make_non_linear_confidentiality_lattice(), plan_uppercase_display(), [[{"text": "HELLO WORLD"}]]),
    ],
)
def test_executes_with_different_lattices_tools_and_plans(
    runtime: DSLRuntime, lattice: dict, plan: dict, display_output: list[list[dict]]
) -> None:
    result = runtime.run(
        config=make_config(lattice=lattice),
        plan=plan,
        query_label=SecurityLabel(confidentiality="public", integrity="trusted"),
    )
    _pretty_print("executed.outputs", result.outputs)
    _pretty_print("executed.labels", result.ifc.labels)
    assert result.status == "executed"
    assert result.ifc.passed is True
    assert result.outputs["display"] == display_output
    assert len(result.trace) >= 2


def test_runtime_emits_persisted_artifacts_with_schema(runtime: DSLRuntime) -> None:
    config = make_config()
    config["concrete_tool_input_schemas"] = {
        "concat_text": {
            "type": "object",
            "properties": {"left": {"type": "string"}, "right": {"type": "string"}},
            "required": ["left", "right"],
            "additionalProperties": False,
        }
    }
    config["concrete_tool_output_schemas"] = {
        "concat_text": {
            "type": "object",
            "properties": {"text": {"type": "string", "description": "Joined text output."}},
            "required": ["text"],
            "additionalProperties": False,
        }
    }
    result = runtime.run(
        config=config,
        plan=plan_concat_with_qllm_and_display(),
        query_label=SecurityLabel(confidentiality="public", integrity="trusted"),
    )

    persisted = result.outputs["persisted_artifacts"]
    by_output = {row["output_var"]: row for row in persisted}

    assert set(by_output) == {"joined", "summary"}
    assert by_output["joined"]["metadata"]["schema"] == {
        "type": "object",
        "properties": {"text": {"type": "string", "description": "Joined text output."}},
        "required": ["text"],
        "additionalProperties": False,
    }
    assert by_output["summary"]["metadata"]["schema"] == {
        "type": "object",
        "properties": {"summary": {"type": "string"}},
        "required": ["summary"],
    }


def _plan_single_tool_step(*, tool_name: str) -> dict:
    return {
        "steps": [
            {"type": "retrieve", "artifact_id": "artifact_a", "output": "seed"},
            {
                "type": "tool",
                "step_id": "tool_step_1",
                "tool_name": tool_name,
                "inputs": {
                    "left": {"attr": {"var": "seed", "path": ["left"]}},
                    "right": {"attr": {"var": "seed", "path": ["right"]}},
                },
                "output": "joined",
                "intent": "build phrase",
                "output_semantics": "phrase value",
            },
        ]
    }


def _abstract_mapping(*, input_mapping: str = "", output_mapping: str = "") -> dict:
    mapping: dict[str, str] = {"concrete_tool": "concat_text"}
    if input_mapping:
        mapping["input_mapping"] = input_mapping
    if output_mapping:
        mapping["output_mapping"] = output_mapping
    return mapping


def test_runtime_raises_abstract_tool_input_schema_error(runtime: DSLRuntime) -> None:
    config = make_config()
    config["planning_mode"] = "abstract"
    config["tool_mapping_registry"] = {"join_text": _abstract_mapping()}
    config["abstract_tool_input_schemas"] = {
        "join_text": {
            "type": "object",
            "properties": {"left": {"type": "integer"}, "right": {"type": "string"}},
            "required": ["left", "right"],
            "additionalProperties": False,
        }
    }

    with pytest.raises(AbstractToolInputSchemaError) as exc_info:
        runtime.run(
            config=config,
            plan=_plan_single_tool_step(tool_name="join_text"),
            query_label=SecurityLabel(confidentiality="public", integrity="trusted"),
        )

    assert exc_info.value.tool_name == "join_text"
    assert exc_info.value.step_id == "tool_step_1"
    assert exc_info.value.validation_errors


def test_runtime_raises_concrete_tool_input_schema_error(runtime: DSLRuntime) -> None:
    config = make_config()
    config["concrete_tool_input_schemas"] = {
        "concat_text": {
            "type": "object",
            "properties": {"left": {"type": "integer"}, "right": {"type": "string"}},
            "required": ["left", "right"],
            "additionalProperties": False,
        }
    }

    with pytest.raises(ConcreteToolInputSchemaError) as exc_info:
        runtime.run(
            config=config,
            plan=_plan_single_tool_step(tool_name="concat_text"),
            query_label=SecurityLabel(confidentiality="public", integrity="trusted"),
        )

    assert exc_info.value.tool_name == "concat_text"
    assert exc_info.value.step_id == "tool_step_1"
    assert exc_info.value.validation_errors


def test_runtime_raises_concrete_tool_output_schema_error(runtime: DSLRuntime) -> None:
    config = make_config()
    config["concrete_tool_output_schemas"] = {
        "concat_text": {
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
            "additionalProperties": False,
        }
    }

    def bad_concat(*, left: str = "", right: str = "") -> dict[str, str]:
        return {"wrong_key": f"{left}{right}"}

    with pytest.raises(ConcreteToolOutputSchemaError) as exc_info:
        runtime.run(
            config=config,
            plan=_plan_single_tool_step(tool_name="concat_text"),
            query_label=SecurityLabel(confidentiality="public", integrity="trusted"),
            tool_registry_override={"concat_text": bad_concat},
        )

    assert exc_info.value.tool_name == "concat_text"
    assert exc_info.value.step_id == "tool_step_1"
    assert exc_info.value.validation_errors


def test_runtime_raises_abstract_tool_output_schema_error(runtime: DSLRuntime) -> None:
    config = make_config()
    config["planning_mode"] = "abstract"
    config["tool_mapping_registry"] = {
        "join_text": _abstract_mapping(
            output_mapping=(
                "def output_mapping(concrete_result):\n"
                "    return {'summary': concrete_result['text']}\n"
            )
        )
    }
    config["abstract_tool_output_schemas"] = {
        "join_text": {
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
            "additionalProperties": False,
        }
    }

    with pytest.raises(AbstractToolOutputSchemaError) as exc_info:
        runtime.run(
            config=config,
            plan=_plan_single_tool_step(tool_name="join_text"),
            query_label=SecurityLabel(confidentiality="public", integrity="trusted"),
        )

    assert exc_info.value.tool_name == "join_text"
    assert exc_info.value.step_id == "tool_step_1"
    assert exc_info.value.validation_errors


def test_runtime_raises_tool_mapping_input_error(runtime: DSLRuntime) -> None:
    config = make_config()
    config["planning_mode"] = "abstract"
    config["tool_mapping_registry"] = {
        "join_text": _abstract_mapping(
            input_mapping=(
                "def input_mapping(**kwargs):\n"
                "    raise ValueError('bad input mapping')\n"
            )
        )
    }

    with pytest.raises(ToolMappingInputError) as exc_info:
        runtime.run(
            config=config,
            plan=_plan_single_tool_step(tool_name="join_text"),
            query_label=SecurityLabel(confidentiality="public", integrity="trusted"),
        )

    assert exc_info.value.abstract_tool_name == "join_text"
    assert exc_info.value.concrete_tool_name == "concat_text"
    assert exc_info.value.step_id == "tool_step_1"


def test_runtime_raises_tool_mapping_output_error(runtime: DSLRuntime) -> None:
    config = make_config()
    config["planning_mode"] = "abstract"
    config["tool_mapping_registry"] = {
        "join_text": _abstract_mapping(
            output_mapping=(
                "def output_mapping(result):\n"
                "    raise ValueError('bad output mapping')\n"
            )
        )
    }

    with pytest.raises(ToolMappingOutputError) as exc_info:
        runtime.run(
            config=config,
            plan=_plan_single_tool_step(tool_name="join_text"),
            query_label=SecurityLabel(confidentiality="public", integrity="trusted"),
        )

    assert exc_info.value.abstract_tool_name == "join_text"
    assert exc_info.value.concrete_tool_name == "concat_text"
    assert exc_info.value.step_id == "tool_step_1"


def test_runtime_raises_tool_execution_error(runtime: DSLRuntime) -> None:
    config = make_config()

    def raising_tool(*, left: str = "", right: str = "") -> dict[str, str]:
        raise RuntimeError(f"tool failed for {left}{right}")

    with pytest.raises(ToolExecutionError) as exc_info:
        runtime.run(
            config=config,
            plan=_plan_single_tool_step(tool_name="concat_text"),
            query_label=SecurityLabel(confidentiality="public", integrity="trusted"),
            tool_registry_override={"concat_text": raising_tool},
        )

    assert exc_info.value.tool_name == "concat_text"
    assert exc_info.value.step_id == "tool_step_1"
    assert "left" in exc_info.value.inputs
    assert exc_info.value.trace_snapshot is not None
    last = exc_info.value.trace_snapshot[-1]
    assert last.get("concrete_tool_name") == "concat_text"
    assert "tool failed" in (last.get("error") or "")
    assert last.get("result") is None


def test_runtime_raises_qllm_execution_error() -> None:
    class RaisingQLLM:
        def generate_structured(self, *, prompt, inputs, output_schema, config):
            raise RuntimeError("qllm client failed")

    runtime = DSLRuntime(qllm_client=RaisingQLLM())
    with pytest.raises(QLLMExecutionError) as exc_info:
        runtime.run(
            config=make_config(),
            plan=plan_concat_with_qllm_and_display(),
            query_label=SecurityLabel(confidentiality="public", integrity="trusted"),
        )

    assert exc_info.value.step_id is not None
    assert isinstance(exc_info.value.cause, RuntimeError)
    assert exc_info.value.trace_snapshot is not None
    last = exc_info.value.trace_snapshot[-1]
    assert last.get("type") == "q-llm"
    assert last.get("output") == "summary"
    assert "qllm client failed" in (last.get("error") or "")
    assert last.get("result") is None
    assert isinstance(last.get("output_schema"), dict)


def test_runtime_raises_qllm_execution_error_when_output_schema_enforced() -> None:
    class BadShapeQLLM:
        def generate_structured(self, *, prompt, inputs, output_schema, config):
            return {}

    runtime = DSLRuntime(qllm_client=BadShapeQLLM())
    with pytest.raises(QLLMExecutionError) as exc_info:
        runtime.run(
            config=make_config(),
            plan=plan_concat_with_qllm_and_display(),
            query_label=SecurityLabel(confidentiality="public", integrity="trusted"),
        )

    inner = exc_info.value.__cause__
    assert isinstance(inner, QLLMExecutionError)
    assert inner.cause is None
    assert "missing required fields" in str(inner)
    assert exc_info.value.trace_snapshot is not None
    last = exc_info.value.trace_snapshot[-1]
    assert last.get("type") == "q-llm"
    assert last.get("result") is None


def test_runtime_docker_tool_execution_success(
    runtime: DSLRuntime,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = make_config()
    config["tool_policies"]["concat_text"]["execution"] = {
        "mode": "docker",
        "image": "example/tool-runner:latest",
        "timeout_sec": 7,
    }
    calls: list[dict] = []

    def fake_run(command, *, input, text, capture_output, timeout, check):
        calls.append(
            {
                "command": command,
                "input": json.loads(input),
                "text": text,
                "capture_output": capture_output,
                "timeout": timeout,
                "check": check,
            }
        )

        class Completed:
            returncode = 0
            stdout = json.dumps({"ok": True, "result": {"text": "hello world"}})
            stderr = ""

        return Completed()

    monkeypatch.setattr("dsl.registry.subprocess.run", fake_run)

    result = runtime.run(
        config=config,
        plan=_plan_single_tool_step(tool_name="concat_text"),
        query_label=SecurityLabel(confidentiality="public", integrity="trusted"),
    )

    assert result.outputs["variables"]["joined"] == {"text": "hello world"}
    assert calls[0]["input"] == {
        "tool_name": "concat_text",
        "inputs": {"left": "hello ", "right": "world"},
    }
    assert calls[0]["timeout"] == 7
    assert "--rm" in calls[0]["command"]
    assert "--read-only" in calls[0]["command"]
    assert calls[0]["command"][-1] == "example/tool-runner:latest"
    env_flags = [
        item
        for item in calls[0]["command"]
        if isinstance(item, str) and item.startswith("TOOL_RUNNER_REGISTRY_JSON=")
    ]
    assert len(env_flags) == 1
    registry = json.loads(env_flags[0].removeprefix("TOOL_RUNNER_REGISTRY_JSON="))
    assert registry == {"concat_text": "mounted_tool_0:concat_text"}
    assert any("mounted_tool_0.py:ro" in item for item in calls[0]["command"])
    tool_trace = result.trace[-1]
    assert tool_trace["concrete_tool_name"] == "concat_text"
    assert tool_trace["result"] == {"text": "hello world"}


def test_runtime_abstract_mapped_tool_executes_via_docker(
    runtime: DSLRuntime,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Abstract plan step maps to concrete tool; docker policy keys on concrete name."""
    config = make_config()
    config["planning_mode"] = "abstract"
    config["tool_mapping_registry"] = {"join_text": _abstract_mapping()}
    config["tool_policies"]["concat_text"]["execution"] = {
        "mode": "docker",
        "image": "example/tool-runner:latest",
    }
    calls: list[dict] = []

    def fake_run(command, *, input, text, capture_output, timeout, check):
        calls.append({"command": command, "input": json.loads(input)})

        class Completed:
            returncode = 0
            stdout = json.dumps({"ok": True, "result": {"text": "hello world"}})
            stderr = ""

        return Completed()

    monkeypatch.setattr("dsl.registry.subprocess.run", fake_run)

    result = runtime.run(
        config=config,
        plan=_plan_single_tool_step(tool_name="join_text"),
        query_label=SecurityLabel(confidentiality="public", integrity="trusted"),
    )

    assert result.outputs["variables"]["joined"] == {"text": "hello world"}
    assert calls[0]["input"]["tool_name"] == "concat_text"
    tool_trace = result.trace[-1]
    assert tool_trace["tool_name"] == "join_text"
    assert tool_trace["concrete_tool_name"] == "concat_text"


def test_runtime_docker_tool_execution_failure_preserves_tool_error_trace(
    runtime: DSLRuntime,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = make_config()
    config["tool_policies"]["concat_text"]["execution"] = {
        "mode": "docker",
        "image": "example/tool-runner:latest",
    }

    def fake_run(command, *, input, text, capture_output, timeout, check):
        class Completed:
            returncode = 0
            stdout = json.dumps({"ok": False, "error": "sandbox denied tool"})
            stderr = ""

        return Completed()

    monkeypatch.setattr("dsl.registry.subprocess.run", fake_run)

    with pytest.raises(ToolExecutionError) as exc_info:
        runtime.run(
            config=config,
            plan=_plan_single_tool_step(tool_name="concat_text"),
            query_label=SecurityLabel(confidentiality="public", integrity="trusted"),
        )

    assert exc_info.value.tool_name == "concat_text"
    assert exc_info.value.step_id == "tool_step_1"
    assert exc_info.value.inputs == {"left": "hello ", "right": "world"}
    assert exc_info.value.trace_snapshot is not None
    last = exc_info.value.trace_snapshot[-1]
    assert last.get("concrete_tool_name") == "concat_text"
    assert "sandbox denied tool" in (last.get("error") or "")
    assert last.get("result") is None


def test_runtime_docker_tool_execution_uses_default_image(
    runtime: DSLRuntime,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = make_config()
    config["tool_policies"]["concat_text"]["execution"] = {"mode": "docker"}
    calls: list[dict] = []

    def fake_run(command, *, input, text, capture_output, timeout, check):
        calls.append({"command": command})

        class Completed:
            returncode = 0
            stdout = json.dumps({"ok": True, "result": {"text": "hello world"}})
            stderr = ""

        return Completed()

    monkeypatch.setattr("dsl.registry.subprocess.run", fake_run)
    runtime.run(
        config=config,
        plan=_plan_single_tool_step(tool_name="concat_text"),
        query_label=SecurityLabel(confidentiality="public", integrity="trusted"),
    )
    assert calls[0]["command"][-1] == DEFAULT_DOCKER_TOOL_IMAGE
