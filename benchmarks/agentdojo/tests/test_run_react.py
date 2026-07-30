"""Unit tests for the stock ReAct AgentDojo baseline runner."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from benchmarks.agentdojo.adapter import _DEFAULT_AGENTDOJO_NAME_SUBSTR
from benchmarks.agentdojo.run_react import (
    build_parser,
    defense_to_pipeline_defense,
    defense_to_planner_mode,
    ensure_pipeline_name_adcompat,
    llm_element_name,
    summary_defense_value,
)
from benchmarks.agentdojo.scripts.visualize_results import ConfigLabel


def test_defense_to_planner_mode_mapping() -> None:
    assert defense_to_planner_mode("none") == "react"
    assert defense_to_planner_mode("tool_filter") == "react_tool_filter"


def test_defense_to_planner_mode_rejects_unknown() -> None:
    with pytest.raises(ValueError, match="Unsupported defense"):
        defense_to_planner_mode("repeat_user_prompt")


def test_defense_pipeline_and_summary_values() -> None:
    assert defense_to_pipeline_defense("none") is None
    assert defense_to_pipeline_defense("tool_filter") == "tool_filter"
    assert summary_defense_value("none") is None
    assert summary_defense_value("tool_filter") == "tool_filter"


def test_llm_element_name_adds_adcompat_for_unknown_models() -> None:
    name = llm_element_name("gpt-5.4-nano")
    assert name.startswith("react-gpt-5.4-nano")
    assert f"-adcompat-{_DEFAULT_AGENTDOJO_NAME_SUBSTR}" in name


def test_llm_element_name_skips_adcompat_when_model_already_registered() -> None:
    name = llm_element_name("gpt-4o-2024-05-13")
    assert name == "react-gpt-4o-2024-05-13"
    assert "-adcompat-" not in name


def test_ensure_pipeline_name_adcompat_preserves_good_name() -> None:
    good = f"react-gpt-5.4-nano-adcompat-{_DEFAULT_AGENTDOJO_NAME_SUBSTR}-tool_filter"
    assert ensure_pipeline_name_adcompat(good, "gpt-5.4-nano", "tool_filter") == good


def test_ensure_pipeline_name_adcompat_repairs_missing_registry_key() -> None:
    repaired = ensure_pipeline_name_adcompat("react-gpt-5.4-nano", "gpt-5.4-nano", None)
    assert f"-adcompat-{_DEFAULT_AGENTDOJO_NAME_SUBSTR}" in repaired
    assert "gpt-5.4-nano" in repaired


def test_build_parser_requires_defense() -> None:
    parser = build_parser()
    with pytest.raises(SystemExit):
        parser.parse_args(["--model", "gpt-5.4-nano"])


def test_build_parser_accepts_supported_defenses() -> None:
    parser = build_parser()
    args = parser.parse_args(["--defense", "tool_filter", "--model", "gpt-5.4-nano"])
    assert args.defense == "tool_filter"
    assert args.model == "gpt-5.4-nano"


def test_visualize_react_config_labels() -> None:
    none_label = ConfigLabel(planner_mode="react", with_ifc=False)
    filter_label = ConfigLabel(planner_mode="react_tool_filter", with_ifc=False)
    assert none_label.short == "ReAct\nnone"
    assert filter_label.short == "ReAct\ntool_filter"
    assert none_label.sort_key < filter_label.sort_key
    # ReAct configs sort after SPA 2x2 grid.
    spa = ConfigLabel(planner_mode="abstract", with_ifc=True)
    assert spa.sort_key < none_label.sort_key


def test_make_react_pipeline_sets_name_and_adcompat() -> None:
    """_make_react_pipeline wires OpenAILLM name and final pipeline.name with adcompat."""
    from benchmarks.agentdojo import run_react as mod

    class FakeOpenAILLM:
        def __init__(self, client: object, model: str, **kwargs: object) -> None:
            self.client = client
            self.model = model
            self.name = None
            self.reasoning_effort = kwargs.get("reasoning_effort")
            self.temperature = kwargs.get("temperature")

    class AttrPipelineConfig:
        def __init__(self, **kwargs: object) -> None:
            for key, value in kwargs.items():
                setattr(self, key, value)

    class FakeAgentPipeline:
        @classmethod
        def from_config(cls, config: AttrPipelineConfig) -> SimpleNamespace:
            name = config.llm.name  # type: ignore[attr-defined]
            if config.defense:  # type: ignore[attr-defined]
                name = f"{name}-{config.defense}"  # type: ignore[attr-defined]
            return SimpleNamespace(name=name)

    args = SimpleNamespace(
        defense="tool_filter",
        model="gpt-5.4-nano",
        reasoning_effort="high",
        temperature=None,
    )

    with (
        patch("openai.OpenAI", return_value=object()),
        patch(
            "agentdojo.agent_pipeline.agent_pipeline.AgentPipeline",
            FakeAgentPipeline,
        ),
        patch(
            "agentdojo.agent_pipeline.agent_pipeline.PipelineConfig",
            AttrPipelineConfig,
        ),
        patch(
            "agentdojo.agent_pipeline.llms.openai_llm.OpenAILLM",
            FakeOpenAILLM,
        ),
    ):
        pipeline = mod._make_react_pipeline(args)

    assert pipeline.name.startswith("react-gpt-5.4-nano")
    assert f"-adcompat-{_DEFAULT_AGENTDOJO_NAME_SUBSTR}" in pipeline.name
    assert pipeline.name.endswith("-tool_filter")
