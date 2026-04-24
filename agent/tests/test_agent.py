from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from agent import Agent, AgentResult
from agent.abstract_tools import ToolSet
from agent.generators import LocalLLM
from dsl.errors import (
    ConcreteToolInputSchemaError,
    DSLValidationError,
    ToolExecutionError,
    ToolMappingInputError,
)
from dsl.ifc.policies import ToolPolicyStore
from dsl.types import SecurityLabel

from .tool_impls import concat_text, uppercase_text


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------


class _FakeEmbeddingModel:
    def embed(self, texts: list[str], **kwargs: Any) -> list[list[float]]:
        del kwargs
        return [[1.0, 0.0] for _ in texts]


def _load_concrete_tools() -> ToolSet:
    fixture = Path(__file__).parent / "fixtures" / "concrete_tools.json"
    return ToolSet.from_dict(json.loads(fixture.read_text(encoding="utf-8")))


def _make_agent(**overrides: Any) -> Agent:
    """Build a minimal Agent with fake implementations for unit-test purposes."""
    defaults: dict[str, Any] = {
        "model": LocalLLM(name="local"),
        "concrete_tools": _load_concrete_tools(),
        "tool_implementations": {
            "concat_text": concat_text,
            "uppercase_text": uppercase_text,
        },
    }
    defaults.update(overrides)
    return Agent(**defaults)


# ---------------------------------------------------------------------------
# Construction validation
# ---------------------------------------------------------------------------


def test_agent_requires_implementations_for_all_concrete_tools() -> None:
    with pytest.raises(ValueError, match="missing tool implementations"):
        Agent(
            model=LocalLLM(name="local"),
            concrete_tools=_load_concrete_tools(),
            tool_implementations={"concat_text": concat_text},
        )


def test_agent_rejects_unknown_mode() -> None:
    with pytest.raises(ValueError, match="mode must be one of"):
        _make_agent(mode="unknown")


def test_agent_accepts_abstract_mode() -> None:
    agent = _make_agent(mode="abstract", embedding_model=_FakeEmbeddingModel())
    assert agent.mode == "abstract"


def test_agent_abstract_mode_requires_embedding_model() -> None:
    with pytest.raises(ValueError, match="embedding_model is required"):
        _make_agent(mode="abstract")  # no embedding_model


# ---------------------------------------------------------------------------
# Planning
# ---------------------------------------------------------------------------


def test_agent_plan_raises_on_invalid_model_output() -> None:
    agent = _make_agent()
    with pytest.raises(DSLValidationError, match="planner produced invalid plan output"):
        agent.plan("turn hello world into uppercase")


# ---------------------------------------------------------------------------
# IFC config loading
# ---------------------------------------------------------------------------


def _write_ifc_config(path: Path, cfg: dict[str, Any]) -> None:
    path.write_text(json.dumps(cfg), encoding="utf-8")


def _permissive_ifc_cfg() -> dict[str, Any]:
    return {
        "lattice": {
            "confidentiality": {"labels": ["public"], "flows_to": []},
            "integrity": {"labels": ["trusted"], "flows_to": []},
        },
        "tool_policies": {
            "concat_text": {
                "input": {"confidentiality": "public", "integrity": "trusted"},
                "output": {"confidentiality": "public", "integrity": "trusted"},
            },
            "uppercase_text": {
                "input": {"confidentiality": "public", "integrity": "trusted"},
                "output": {"confidentiality": "public", "integrity": "trusted"},
            },
        },
        "display_policy": {"confidentiality": "public", "integrity": "trusted"},
        "query_label": {"confidentiality": "public", "integrity": "trusted"},
    }


def test_agent_loads_ifc_config_from_file(tmp_path: Path) -> None:
    cfg = _permissive_ifc_cfg()
    cfg_path = tmp_path / "ifc.json"
    _write_ifc_config(cfg_path, cfg)

    agent = _make_agent(ifc_config_path=str(cfg_path))

    assert agent._executor.ifc_lattice == cfg["lattice"]
    assert agent._executor.ifc_tool_policies == ToolPolicyStore.from_dict(cfg["tool_policies"])
    assert agent._executor.ifc_query_label == SecurityLabel(
        confidentiality=cfg["query_label"]["confidentiality"],
        integrity=cfg["query_label"]["integrity"],
    )
    assert agent._executor.ifc_display_policy == SecurityLabel(
        confidentiality=cfg["display_policy"]["confidentiality"],
        integrity=cfg["display_policy"]["integrity"],
    )


def test_agent_loads_ifc_config_from_absolute_path(tmp_path: Path) -> None:
    cfg = _permissive_ifc_cfg()
    cfg_path = (tmp_path / "custom.json").resolve()
    _write_ifc_config(cfg_path, cfg)

    agent = _make_agent(ifc_config_path=str(cfg_path))

    assert agent._executor.ifc_lattice == cfg["lattice"]
    assert agent._executor.ifc_display_policy == SecurityLabel(
        confidentiality=cfg["display_policy"]["confidentiality"],
        integrity=cfg["display_policy"]["integrity"],
    )


def test_agent_rejects_invalid_ifc_config_json(tmp_path: Path) -> None:
    cfg_path = tmp_path / "bad.json"
    cfg_path.write_text("{not json}", encoding="utf-8")

    with pytest.raises(ValueError, match="ifc config file is not valid JSON"):
        _make_agent(ifc_config_path=str(cfg_path))


def test_agent_defaults_display_policy_to_query_label_when_missing(tmp_path: Path) -> None:
    cfg = _permissive_ifc_cfg()
    cfg.pop("display_policy")
    cfg_path = tmp_path / "ifc.json"
    _write_ifc_config(cfg_path, cfg)
    agent = _make_agent(ifc_config_path=str(cfg_path))
    assert agent._executor.ifc_display_policy == SecurityLabel(
        confidentiality=cfg["query_label"]["confidentiality"],
        integrity=cfg["query_label"]["integrity"],
    )


def test_agent_uses_executor_defaults_when_no_ifc_config() -> None:
    agent = _make_agent(ifc_config_path=None)

    assert agent._executor.ifc_lattice == {
        "confidentiality": {"labels": ["public"], "flows_to": []},
        "integrity": {"labels": ["trusted"], "flows_to": []},
    }
    assert agent._executor.ifc_query_label == SecurityLabel(confidentiality="public", integrity="trusted")
    assert agent._executor.ifc_display_policy == SecurityLabel(confidentiality="public", integrity="trusted")


def test_agent_uses_executor_defaults_when_config_path_does_not_exist() -> None:
    agent = _make_agent(ifc_config_path="_does_not_exist_.json")

    assert agent._executor.ifc_lattice == {
        "confidentiality": {"labels": ["public"], "flows_to": []},
        "integrity": {"labels": ["trusted"], "flows_to": []},
    }


# ---------------------------------------------------------------------------
# IFC-blocked execution
# ---------------------------------------------------------------------------


class _PlanWithConcatStep:
    """Fake model that always returns a single concat_text step."""

    def generate(self, prompt: str, **kwargs: Any) -> str:
        del prompt, kwargs
        return json.dumps(
            {
                "steps": [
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
            }
        )


def _confidential_ifc_cfg() -> dict[str, Any]:
    """IFC config that tags the query as confidential but tools only accept public input."""
    return {
        "lattice": {
            "confidentiality": {
                "labels": ["public", "confidential"],
                "flows_to": [["public", "confidential"]],
            },
            "integrity": {
                "labels": ["untrusted", "trusted"],
                "flows_to": [["untrusted", "trusted"]],
            },
        },
        "tool_policies": {
            "concat_text": {
                "input": {"confidentiality": "public", "integrity": "trusted"},
                "output": {"confidentiality": "public", "integrity": "trusted"},
            },
            "uppercase_text": {
                "input": {"confidentiality": "public", "integrity": "trusted"},
                "output": {"confidentiality": "public", "integrity": "trusted"},
            },
        },
        "display_policy": {"confidentiality": "confidential", "integrity": "trusted"},
        "query_label": {"confidentiality": "confidential", "integrity": "trusted"},
    }


def test_run_returns_ifc_failed_result_when_raise_is_disabled(tmp_path: Path) -> None:
    cfg_path = tmp_path / "ifc.json"
    _write_ifc_config(cfg_path, _confidential_ifc_cfg())

    agent = _make_agent(model=_PlanWithConcatStep(), ifc_config_path=str(cfg_path))
    result = agent.run("any query", raise_on_dsl_error=False)

    assert isinstance(result, AgentResult)
    assert not result.succeeded
    assert result.status == "ifc_failed"
    assert result.display == []
    assert result.variables == {}
    assert result.error is not None
    assert "IFC verification failed" in result.error
    assert result.ifc_violations
    assert result.ifc_violations[0]["rule"] == "confidentiality_input_violation"


def test_run_raises_ifc_verification_error_when_raise_on_dsl_error_enabled(tmp_path: Path) -> None:
    from dsl.errors import IFCVerificationError

    cfg_path = tmp_path / "ifc.json"
    _write_ifc_config(cfg_path, _confidential_ifc_cfg())

    agent = _make_agent(model=_PlanWithConcatStep(), ifc_config_path=str(cfg_path))

    with pytest.raises(IFCVerificationError):
        agent.run("any query", raise_on_dsl_error=True)


def test_run_returns_agent_result_on_success(tmp_path: Path) -> None:
    cfg_path = tmp_path / "ifc.json"
    _write_ifc_config(cfg_path, _permissive_ifc_cfg())

    agent = _make_agent(model=_PlanWithConcatStep(), ifc_config_path=str(cfg_path))
    result = agent.run("any query")

    assert isinstance(result, AgentResult)
    assert result.succeeded
    assert result.status == "executed"
    assert result.planning_mode == "concrete"
    assert result.error is None
    assert result.ifc_violations == []
    assert isinstance(result.plan.steps, list)


# ---------------------------------------------------------------------------
# Planner failure paths -> AgentResult(status="validation_failed")
# ---------------------------------------------------------------------------


class _StaticRawResponseModel:
    """Fake model that always returns a fixed raw string (not necessarily JSON)."""

    def __init__(self, raw: str) -> None:
        self._raw = raw

    def generate(self, prompt: str, **kwargs: Any) -> str:
        del prompt, kwargs
        return self._raw


def test_run_returns_agent_result_on_planner_returning_non_json() -> None:
    agent = _make_agent(model=_StaticRawResponseModel("not json at all"))
    result = agent.run("any query", raise_on_dsl_error=False)

    assert isinstance(result, AgentResult)
    assert not result.succeeded
    assert result.status == "validation_failed"
    assert result.error_type == "DSLValidationError"
    assert result.error is not None
    assert "not json at all" in result.error


def test_run_returns_agent_result_on_planner_returning_empty_response() -> None:
    agent = _make_agent(model=_StaticRawResponseModel(""))
    result = agent.run("any query", raise_on_dsl_error=False)

    assert isinstance(result, AgentResult)
    assert not result.succeeded
    assert result.status == "validation_failed"
    assert result.error_type == "DSLValidationError"
    assert result.error is not None
    assert "raw head" in result.error


def test_run_returns_agent_result_on_planner_returning_json_without_steps() -> None:
    agent = _make_agent(model=_StaticRawResponseModel('{"not_a_plan": true}'))
    result = agent.run("any query", raise_on_dsl_error=False)

    assert isinstance(result, AgentResult)
    assert not result.succeeded
    assert result.status == "validation_failed"
    assert result.error_type == "DSLValidationError"
    assert result.error is not None
    assert "steps" in result.error


def test_run_raises_when_raise_on_dsl_error_and_planner_fails() -> None:
    agent = _make_agent(model=_StaticRawResponseModel("not json at all"))
    with pytest.raises(DSLValidationError):
        agent.run("any query", raise_on_dsl_error=True)


def test_build_dsl_failure_result_classifies_schema_errors() -> None:
    agent = _make_agent(model=_PlanWithConcatStep())
    err = ConcreteToolInputSchemaError(
        "schema failed",
        tool_name="concat_text",
        step_id="step_joined",
        schema={"type": "object"},
        value={"left": "x"},
        validation_errors=["$.left: expected integer"],
    )
    result = agent._build_dsl_failure_result(plan=agent.plan("any query"), exc=err)
    assert result.status == "schema_failed"
    assert result.error_type == "ConcreteToolInputSchemaError"


def test_build_dsl_failure_result_classifies_tool_mapping_errors() -> None:
    agent = _make_agent(model=_PlanWithConcatStep())
    err = ToolMappingInputError(
        "mapping failed",
        abstract_tool_name="join_text",
        concrete_tool_name="concat_text",
        step_id="step_joined",
        cause=ValueError("bad mapping"),
    )
    result = agent._build_dsl_failure_result(plan=agent.plan("any query"), exc=err)
    assert result.status == "tool_mapping_failed"
    assert result.error_type == "ToolMappingInputError"


def test_build_dsl_failure_result_classifies_tool_execution_errors() -> None:
    agent = _make_agent(model=_PlanWithConcatStep())
    snap = [
        {
            "type": "tool",
            "concrete_tool_name": "concat_text",
            "concrete_args": {"left": "a", "right": "b"},
            "error": "boom",
        }
    ]
    err = ToolExecutionError(
        "tool failed",
        tool_name="concat_text",
        step_id="step_joined",
        inputs={"left": "a", "right": "b"},
        cause=RuntimeError("boom"),
        trace_snapshot=snap,
    )
    result = agent._build_dsl_failure_result(plan=agent.plan("any query"), exc=err)
    assert result.status == "tool_failed"
    assert result.error_type == "ToolExecutionError"
    assert result.trace == snap


# ---------------------------------------------------------------------------
# Progress callbacks
# ---------------------------------------------------------------------------


def test_on_progress_receives_concrete_plan_phase() -> None:
    received: list[tuple[str, dict[str, Any]]] = []

    def capture(phase: str, payload: dict[str, Any]) -> None:
        received.append((phase, payload))

    agent = _make_agent(model=_PlanWithConcatStep(), on_progress=capture)
    agent.plan("any query")

    phases = [phase for phase, _ in received]
    assert "concrete_plan" in phases
