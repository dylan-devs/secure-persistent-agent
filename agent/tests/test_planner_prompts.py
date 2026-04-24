from __future__ import annotations

from agent.abstract_tools import ToolSet
from agent.planner.prompts import planner_prompt


def test_planner_prompt_includes_optional_context() -> None:
    out = planner_prompt(
        None,
        ToolSet(tools=[]),
        planner_context="Assume calendar year 2024 for AgentDojo workspace.",
    )
    assert "The following is authoritative for **this run only**" in out
    assert "2024" in out
    assert "AgentDojo" in out


def test_planner_prompt_omits_injected_block_when_context_empty() -> None:
    marker = "The following is authoritative for **this run only**"
    base = planner_prompt(None, ToolSet(tools=[]), planner_context=None)
    with_ctx = planner_prompt(None, ToolSet(tools=[]), planner_context="   ")
    assert marker not in base
    assert marker not in with_ctx
