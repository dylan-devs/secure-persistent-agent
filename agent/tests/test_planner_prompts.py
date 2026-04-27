from __future__ import annotations

from agent.abstract_tools import ToolSet
from agent.planner.prompts import planner_prompt


def test_planner_prompt_includes_optional_context() -> None:
    payload = "Assume calendar year 2024 for AgentDojo workspace."
    out = planner_prompt(None, ToolSet(tools=[]), planner_context=payload)
    assert payload in out


def test_planner_prompt_omits_injected_block_when_context_empty() -> None:
    payload = "Assume calendar year 2024 for AgentDojo workspace."
    base = planner_prompt(None, ToolSet(tools=[]), planner_context=None)
    with_ctx = planner_prompt(None, ToolSet(tools=[]), planner_context="   ")
    assert payload not in base
    assert payload not in with_ctx
