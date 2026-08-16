from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from agent import Agent, AgentResult, NoMappingCandidatesError, NoSuccessfulToolMappingError
from agent.abstract_tools import ToolSet
from agent.errors import InvalidModelResponseError
from agent.generators import LocalLLM
from dsl.errors import (
    ConcreteToolInputSchemaError,
    DSLValidationError,
    QLLMExecutionError,
    ToolExecutionError,
    ToolMappingInputError,
)
from dsl.ifc.policies import ToolPolicyStore
from dsl.types import DEFAULT_DOCKER_TOOL_IMAGE, SecurityLabel

from .tool_impls import concat_text, uppercase_text


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------


class _FakeEmbeddingModel:
    def embed(self, texts: list[str], **kwargs: Any) -> list[list[float]]:
        del kwargs
        return [[1.0, 0.0] for _ in texts]


class _StaticEmbeddingModel:
    def __init__(self, vectors: list[list[float]]) -> None:
        self._vectors = vectors

    def embed(self, texts: list[str], **kwargs: Any) -> list[list[float]]:
        del kwargs
        if len(texts) != len(self._vectors):
            raise AssertionError("unexpected number of texts for embedding")
        return self._vectors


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
    with pytest.raises(InvalidModelResponseError, match="planner model produced invalid output"):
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


def test_agent_loads_tool_execution_policies_from_ifc_config(tmp_path: Path) -> None:
    cfg = _permissive_ifc_cfg()
    cfg["tool_policies"]["concat_text"]["execution"] = {"mode": "docker", "timeout_sec": 11}
    cfg["tool_policies"]["uppercase_text"]["execution"] = {
        "mode": "docker",
        "image": "example/custom-image:latest",
        "network": "bridge",
    }
    cfg_path = tmp_path / "ifc.json"
    _write_ifc_config(cfg_path, cfg)
    agent = _make_agent(ifc_config_path=str(cfg_path))
    assert agent._executor.tool_execution_policies["concat_text"].mode == "docker"
    assert agent._executor.tool_execution_policies["concat_text"].image == DEFAULT_DOCKER_TOOL_IMAGE
    assert agent._executor.tool_execution_policies["concat_text"].timeout_sec == 11
    assert agent._executor.tool_execution_policies["uppercase_text"].image == "example/custom-image:latest"
    assert agent._executor.tool_execution_policies["uppercase_text"].network == "bridge"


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
# Planner failure paths: bad JSON -> agent_failed; invalid plan shape -> validation_failed
# ---------------------------------------------------------------------------


class _StaticRawResponseModel:
    """Fake model that always returns a fixed raw string (not necessarily JSON)."""

    def __init__(self, raw: str) -> None:
        self._raw = raw

    def generate(self, prompt: str, **kwargs: Any) -> str:
        del prompt, kwargs
        return self._raw


class _ExplodingModel:
    def generate(self, prompt: str, **kwargs: Any) -> str:
        del prompt, kwargs
        raise RuntimeError("planner backend crashed")


class _QueuedRawResponseModel:
    def __init__(self, responses: list[str]) -> None:
        self._responses = responses

    def generate(self, prompt: str, **kwargs: Any) -> str:
        del prompt, kwargs
        if not self._responses:
            raise AssertionError("unexpected model call")
        return self._responses.pop(0)


def _abstract_lookup_tool_json() -> str:
    return json.dumps(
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


def _abstract_lookup_plan_json() -> str:
    return json.dumps(
        {
            "steps": [
                {
                    "type": "tool",
                    "step_id": "lookup",
                    "tool_name": "lookup_profile",
                    "inputs": {"person_name": "Ada"},
                    "output": "profile",
                    "intent": "lookup profile",
                    "output_semantics": "profile details",
                }
            ]
        }
    )


def _abstract_join_tool_suite_json() -> str:
    return json.dumps(
        {
            "tools": [
                {
                    "name": "join_text",
                    "description": "Join two pieces of text.",
                    "input_schema": {
                        "type": "object",
                        "properties": {
                            "left": {"type": "string"},
                            "right": {"type": "string"},
                        },
                        "required": ["left", "right"],
                        "additionalProperties": False,
                    },
                    "output_schema": {
                        "type": "object",
                        "properties": {"text": {"type": "string"}},
                        "required": ["text"],
                        "additionalProperties": False,
                    },
                },
                {
                    "name": "unused_environment_tool",
                    "description": "A reusable tool that is not needed by this plan.",
                    "input_schema": {
                        "type": "object",
                        "properties": {"query": {"type": "string"}},
                        "required": ["query"],
                        "additionalProperties": False,
                    },
                    "output_schema": {
                        "type": "object",
                        "properties": {"result": {"type": "string"}},
                        "required": ["result"],
                        "additionalProperties": False,
                    },
                },
            ]
        }
    )


def _abstract_join_plan_json() -> str:
    return json.dumps(
        {
            "steps": [
                {
                    "type": "tool",
                    "step_id": "join",
                    "tool_name": "join_text",
                    "inputs": {"left": "hello ", "right": "world"},
                    "output": "joined",
                    "intent": "join text",
                    "output_semantics": "joined text",
                },
                {"type": "display", "step_id": "show", "items": [{"var": "joined"}]},
            ]
        }
    )


def test_run_returns_agent_result_on_planner_returning_non_json() -> None:
    agent = _make_agent(model=_StaticRawResponseModel("not json at all"))
    result = agent.run("any query", raise_on_dsl_error=False)

    assert isinstance(result, AgentResult)
    assert not result.succeeded
    assert result.status == "agent_failed"
    assert result.error_type == "InvalidModelResponseError"
    assert result.error is not None
    assert "not json at all" in result.error
    assert result.error_details.get("stage") == "planner"


def test_run_returns_agent_result_on_planner_returning_empty_response() -> None:
    agent = _make_agent(model=_StaticRawResponseModel(""))
    result = agent.run("any query", raise_on_dsl_error=False)

    assert isinstance(result, AgentResult)
    assert not result.succeeded
    assert result.status == "agent_failed"
    assert result.error_type == "InvalidModelResponseError"
    assert result.error is not None
    assert "raw head" in result.error
    assert result.error_details.get("stage") == "planner"


def test_run_returns_agent_result_on_planner_returning_json_without_steps() -> None:
    agent = _make_agent(model=_StaticRawResponseModel('{"not_a_plan": true}'))
    result = agent.run("any query", raise_on_dsl_error=False)

    assert isinstance(result, AgentResult)
    assert not result.succeeded
    assert result.status == "validation_failed"
    assert result.error_type == "DSLValidationError"
    assert result.error is not None
    assert "steps" in result.error


def test_run_returns_agent_result_on_planner_returning_non_object_step() -> None:
    agent = _make_agent(model=_StaticRawResponseModel('{"steps": ["true_branch先"]}'))
    result = agent.run("any query", raise_on_dsl_error=False)

    assert isinstance(result, AgentResult)
    assert not result.succeeded
    assert result.status == "validation_failed"
    assert result.error_type == "DSLValidationError"
    assert result.error is not None
    assert "steps.0 must be an object" in result.error


def test_run_raises_when_raise_on_dsl_error_and_planner_fails() -> None:
    agent = _make_agent(model=_StaticRawResponseModel("not json at all"))
    with pytest.raises(InvalidModelResponseError):
        agent.run("any query", raise_on_dsl_error=True)


def test_run_returns_agent_failed_on_unexpected_exception() -> None:
    agent = _make_agent(model=_ExplodingModel())
    result = agent.run("any query", raise_on_dsl_error=False)

    assert isinstance(result, AgentResult)
    assert not result.succeeded
    assert result.status == "agent_failed"
    assert result.error_type == "RuntimeError"
    assert result.error is not None
    assert "unexpected internal error" in result.error
    assert result.error_details.get("stage") == "agent.run"
    assert "planner backend crashed" in str(result.error_details.get("traceback", ""))


def test_run_reraises_unexpected_exception_when_raise_on_dsl_error_enabled() -> None:
    agent = _make_agent(model=_ExplodingModel())
    with pytest.raises(RuntimeError, match="planner backend crashed"):
        agent.run("any query", raise_on_dsl_error=True)


# ---------------------------------------------------------------------------
# Abstract mapping failure paths -> AgentResult(status="tool_mapping_failed")
# ---------------------------------------------------------------------------


def test_run_returns_agent_result_when_no_mapping_candidates_pass_threshold() -> None:
    agent = _make_agent(
        mode="abstract",
        model=_QueuedRawResponseModel([_abstract_lookup_tool_json(), _abstract_lookup_plan_json()]),
        embedding_model=_StaticEmbeddingModel([[1.0, 0.0], [0.0, 1.0], [0.0, 1.0]]),
        mapping_similarity_threshold=0.5,
    )

    result = agent.run("map this abstract task", raise_on_dsl_error=False)

    assert isinstance(result, AgentResult)
    assert not result.succeeded
    assert result.status == "tool_mapping_failed"
    assert result.error_type == NoMappingCandidatesError.__name__
    assert result.plan.steps[0].payload["tool_name"] == "lookup_profile"
    assert result.abstract_tools.tools[0].name == "lookup_profile"
    assert result.error_details["abstract_tool_name"] == "lookup_profile"
    assert result.error_details["similarity_threshold"] == pytest.approx(0.5)
    assert result.error_details["candidate_count"] == 0


def test_run_returns_agent_result_when_pairwise_mapping_has_no_successes() -> None:
    agent = _make_agent(
        mode="abstract",
        model=_QueuedRawResponseModel(
            [
                _abstract_lookup_tool_json(),
                _abstract_lookup_plan_json(),
                json.dumps(
                    {
                        "abstract_tool": "lookup_profile",
                        "concrete_tool": "concat_text",
                        "status": "failure",
                        "rationale": "cannot support needed shape",
                        "error": "missing capability",
                    }
                ),
            ]
        ),
        embedding_model=_StaticEmbeddingModel([[1.0, 0.0], [1.0, 0.0], [1.0, 0.0]]),
        mapping_similarity_threshold=0.0,
        mapping_max_candidates_per_abstract=1,
    )

    result = agent.run("map this abstract task", raise_on_dsl_error=False)

    assert isinstance(result, AgentResult)
    assert not result.succeeded
    assert result.status == "tool_mapping_failed"
    assert result.error_type == NoSuccessfulToolMappingError.__name__
    assert result.error_details["abstract_tool_name"] == "lookup_profile"
    assert result.error_details["candidate_count"] == 1
    assert result.error_details["candidate_errors"] == ["concat_text (sim=1.000): missing capability"]
    assert result.error_details["candidates"][0]["status"] == "failure"


class _SequencedModelCapturingDevPrompts:
    """Drives an abstract run; records ``developer_prompt`` for each ``generate`` call."""

    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)
        self.developer_prompts: list[str] = []

    def generate(self, prompt: str, **kwargs: Any) -> str:
        self.developer_prompts.append(str(kwargs.get("developer_prompt", "")))
        if not self._responses:
            raise AssertionError("no queued model response")
        return self._responses.pop(0)


def test_abstract_run_passes_operational_contexts_to_prompts() -> None:
    mapping_ok = json.dumps(
        {
            "abstract_tool": "join_text",
            "concrete_tool": "concat_text",
            "status": "success",
            "input_mapping": "def input_mapping(left, right):\n    return {'left': left, 'right': right}\n",
            "output_mapping": "def output_mapping(result):\n    return {'text': result['text']}\n",
            "rationale": "same text concatenation capability",
        }
    )
    model = _SequencedModelCapturingDevPrompts(
        [_abstract_join_tool_suite_json(), _abstract_join_plan_json(), mapping_ok]
    )
    agent = _make_agent(
        model=model,
        mode="abstract",
        embedding_model=_StaticEmbeddingModel([[1.0, 0.0], [1.0, 0.0], [0.0, 1.0]]),
        mapping_similarity_threshold=0.0,
        mapping_max_candidates_per_abstract=1,
    )
    marker_a = "CTX_ABSTRACT_UNIQ_7e2a"
    marker_p = "CTX_PLANNER_UNIQ_4b1c"
    marker_m = "CTX_MAPPER_UNIQ_9d3f"
    result = agent.run(
        "join hello and world",
        raise_on_dsl_error=False,
        abstract_context=marker_a,
        planner_context=marker_p,
        mapper_context=marker_m,
    )
    assert result.succeeded
    assert len(model.developer_prompts) == 3
    assert marker_a in model.developer_prompts[0]
    assert marker_p in model.developer_prompts[1]
    assert marker_m in model.developer_prompts[2]


def test_abstract_run_maps_only_tools_referenced_by_plan() -> None:
    agent = _make_agent(
        mode="abstract",
        model=_QueuedRawResponseModel(
            [
                _abstract_join_tool_suite_json(),
                _abstract_join_plan_json(),
                json.dumps(
                    {
                        "abstract_tool": "join_text",
                        "concrete_tool": "concat_text",
                        "status": "success",
                        "input_mapping": "def input_mapping(left, right):\n    return {'left': left, 'right': right}\n",
                        "output_mapping": "def output_mapping(result):\n    return {'text': result['text']}\n",
                        "rationale": "same text concatenation capability",
                    }
                ),
            ]
        ),
        embedding_model=_StaticEmbeddingModel([[1.0, 0.0], [1.0, 0.0], [0.0, 1.0]]),
        mapping_similarity_threshold=0.0,
        mapping_max_candidates_per_abstract=1,
    )

    result = agent.run("join hello and world", raise_on_dsl_error=False)

    assert result.succeeded
    assert result.display == [[{"text": "hello world"}]]
    assert result.tool_mappings is not None
    assert [mapping.abstract_tool for mapping in result.tool_mappings.mappings] == ["join_text"]
    assert "unused_environment_tool" not in result.tool_mappings.as_runtime_registry()


def test_run_reraises_agent_mapping_error_when_raise_on_dsl_error_enabled() -> None:
    agent = _make_agent(
        mode="abstract",
        model=_QueuedRawResponseModel([_abstract_lookup_tool_json(), _abstract_lookup_plan_json()]),
        embedding_model=_StaticEmbeddingModel([[1.0, 0.0], [0.0, 1.0], [0.0, 1.0]]),
        mapping_similarity_threshold=0.5,
    )

    with pytest.raises(NoMappingCandidatesError):
        agent.run("map this abstract task", raise_on_dsl_error=True)


def test_build_failure_result_classifies_schema_errors() -> None:
    agent = _make_agent(model=_PlanWithConcatStep())
    err = ConcreteToolInputSchemaError(
        "schema failed",
        tool_name="concat_text",
        step_id="step_joined",
        schema={"type": "object"},
        value={"left": "x"},
        validation_errors=["$.left: expected integer"],
    )
    result = agent._build_failure_result(plan=agent.plan("any query"), exc=err)
    assert result.status == "schema_failed"
    assert result.error_type == "ConcreteToolInputSchemaError"


def test_build_failure_result_classifies_tool_mapping_errors() -> None:
    agent = _make_agent(model=_PlanWithConcatStep())
    err = ToolMappingInputError(
        "mapping failed",
        abstract_tool_name="join_text",
        concrete_tool_name="concat_text",
        step_id="step_joined",
        cause=ValueError("bad mapping"),
    )
    result = agent._build_failure_result(plan=agent.plan("any query"), exc=err)
    assert result.status == "tool_mapping_failed"
    assert result.error_type == "ToolMappingInputError"


def test_build_failure_result_classifies_tool_execution_errors() -> None:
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
    result = agent._build_failure_result(plan=agent.plan("any query"), exc=err)
    assert result.status == "tool_failed"
    assert result.error_type == "ToolExecutionError"
    assert result.trace == snap


def test_build_failure_result_classifies_qllm_execution_errors() -> None:
    agent = _make_agent(model=_PlanWithConcatStep())
    snap = [
        {
            "type": "q-llm",
            "output": "summary",
            "error": "BadRequestError",
        }
    ]
    err = QLLMExecutionError(
        "q-llm failed",
        step_id="step_q",
        cause=RuntimeError("BadRequestError"),
        output_schema={"type": "object", "properties": {}},
        trace_snapshot=snap,
    )
    result = agent._build_failure_result(plan=agent.plan("any query"), exc=err)
    assert result.status == "qllm_failed"
    assert result.error_type == "QLLMExecutionError"
    assert result.trace == snap


def test_build_failure_result_for_invalid_model_response_error() -> None:
    agent = _make_agent(model=_PlanWithConcatStep())
    err = InvalidModelResponseError("bad", stage="planner")
    result = agent._build_failure_result(plan=agent.plan("any query"), exc=err)
    assert not result.succeeded
    assert result.status == "agent_failed"
    assert result.error_type == "InvalidModelResponseError"
    assert result.error_details == {"stage": "planner"}
    assert result.ifc_violations == []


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


class _CapturingPlannerModel:
    """Returns queued plans and records developer prompts from planner calls."""

    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)
        self.developer_prompts: list[str] = []

    def generate(self, prompt: str, **kwargs: Any) -> str:
        self.developer_prompts.append(str(kwargs.get("developer_prompt", "")))
        if not self._responses:
            raise AssertionError("no queued model response")
        return self._responses.pop(0)


def _retrieve_uppercase_plan_json(artifact_id: str) -> str:
    return json.dumps(
        {
            "steps": [
                {"type": "retrieve", "artifact_id": artifact_id, "output": "joined"},
                {
                    "type": "tool",
                    "step_id": "upper",
                    "tool_name": "uppercase_text",
                    "inputs": {"text": {"attr": {"var": "joined", "path": ["text"]}}},
                    "output": "upper_text",
                    "intent": "uppercase joined text",
                    "output_semantics": "uppercased text",
                },
            ]
        }
    )


def test_run_records_query_history_and_links_artifacts(tmp_path: Path) -> None:
    cfg_path = tmp_path / "ifc.json"
    _write_ifc_config(cfg_path, _permissive_ifc_cfg())

    model = _CapturingPlannerModel(
        [
            json.dumps(
                {
                    "steps": [
                        {
                            "type": "tool",
                            "step_id": "step_joined",
                            "tool_name": "concat_text",
                            "inputs": {"left": "hello ", "right": "world"},
                            "output": "joined",
                            "intent": "join values",
                            "output_semantics": "joined text",
                        }
                    ]
                }
            ),
            _retrieve_uppercase_plan_json("joined:step_joined"),
        ]
    )
    agent = _make_agent(model=model, ifc_config_path=str(cfg_path))

    result_one = agent.run("join hello and world")
    assert result_one.succeeded
    assert agent.persistence.queries_for_planner() == [
        {
            "query_id": "q1",
            "query": "join hello and world",
            "produced_artifacts": ["joined:step_joined"],
        }
    ]
    artifact_rows = agent.persistence.artifacts_for_planner()
    assert len(artifact_rows) == 1
    assert artifact_rows[0]["source_query_id"] == "q1"

    result_two = agent.run("uppercase the joined text from before")
    assert result_two.succeeded
    assert len(model.developer_prompts) == 2
    second_prompt = model.developer_prompts[1]
    assert '"query_id": "q1"' in second_prompt
    assert "join hello and world" in second_prompt
    assert agent.persistence.queries_for_planner()[1]["query_id"] == "q2"


def test_run_includes_artifact_values_in_planner_prompt_when_enabled(tmp_path: Path) -> None:
    cfg_path = tmp_path / "ifc.json"
    _write_ifc_config(cfg_path, _permissive_ifc_cfg())

    model = _CapturingPlannerModel(
        [
            json.dumps(
                {
                    "steps": [
                        {
                            "type": "tool",
                            "step_id": "step_joined",
                            "tool_name": "concat_text",
                            "inputs": {"left": "hello ", "right": "world"},
                            "output": "joined",
                            "intent": "join values",
                            "output_semantics": "joined text",
                        }
                    ]
                }
            ),
            json.dumps(
                {
                    "steps": [
                        {
                            "type": "display",
                            "items": ["hello world"],
                        }
                    ]
                }
            ),
        ]
    )
    agent = _make_agent(
        model=model,
        ifc_config_path=str(cfg_path),
        planner_sees_artifact_values=True,
    )

    result_one = agent.run("join hello and world")
    assert result_one.succeeded
    result_two = agent.run("show the joined text from before")
    assert result_two.succeeded
    assert len(model.developer_prompts) == 2
    second_prompt = model.developer_prompts[1]
    assert "Artifact **values are included**" in second_prompt
    assert '"text": "hello world"' in second_prompt
    assert "Values are not included" not in second_prompt
