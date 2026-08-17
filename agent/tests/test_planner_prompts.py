from __future__ import annotations

import json

from agent.abstract_tools import ToolSet
from agent.planner.prompts import (
    V2_PLANNER_PROMPT,
    V2_PLANNER_PROMPT_OPEN_MEMORY,
    planner_prompt,
)


def _spec_before_section_6(text: str) -> str:
    marker = "### 6. Inputs you will receive"
    return text.split(marker, 1)[0]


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


def test_planner_prompt_includes_prior_queries_block() -> None:
    prior = [
        {
            "query_id": "q1",
            "query": "join hello and world",
            "produced_artifacts": ["joined:step1"],
        }
    ]
    out = planner_prompt(None, ToolSet(tools=[]), prior_queries=prior)
    assert "#### Prior queries in this session" in out
    assert '"query_id": "q1"' in out
    assert "join hello and world" in out


def test_planner_prompt_omits_prior_queries_block_when_empty() -> None:
    out = planner_prompt(None, ToolSet(tools=[]), prior_queries=[])
    assert "#### Prior queries in this session" not in out


def test_planner_prompt_serializes_artifacts_as_json_with_source_query_id() -> None:
    artifacts = [
        {
            "reference": "joined:step1",
            "intent": "join",
            "output_semantics": "joined text",
            "schema": {"type": "object"},
            "source_query_id": "q1",
        }
    ]
    out = planner_prompt(artifacts, ToolSet(tools=[]))
    assert '"source_query_id": "q1"' in out
    assert '"reference": "joined:step1"' in out
    assert json.dumps(artifacts, indent=2) in out


def test_planner_prompt_includes_artifact_reuse_guidance() -> None:
    out = planner_prompt(None, ToolSet(tools=[]))
    assert "Prefer `retrieve` when a listed persisted artifact" in out
    assert "**Reuse guidance.**" in out
    assert "Artifact **values are never shown**" in out
    assert "reuse from metadata only" in out


def test_planner_prompt_prior_queries_mentions_followups() -> None:
    prior = [
        {
            "query_id": "q1",
            "query": "open the bill",
            "produced_artifacts": ["bill_text:abc"],
        }
    ]
    out = planner_prompt(None, ToolSet(tools=[]), prior_queries=prior)
    assert "session context for follow-ups" in out
    assert "source_query_id" in out


def test_open_memory_prompt_shares_dsl_and_differs_in_isolation_wording() -> None:
    assert _spec_before_section_6(V2_PLANNER_PROMPT) == _spec_before_section_6(
        V2_PLANNER_PROMPT_OPEN_MEMORY
    )

    defended = planner_prompt(None, ToolSet(tools=[]))
    open_memory = planner_prompt(None, ToolSet(tools=[]), include_artifact_values=True)

    assert "Artifact **values are never shown**" in defended
    assert "reuse from metadata only" in defended
    assert "If a match exists, `retrieve` it by `reference` and continue from there" in defended

    assert "Artifact **values are included**" in open_memory
    assert "use the listed `value` directly as a literal" in open_memory
    assert "Values are not included" not in open_memory
    assert "If a match exists, `retrieve` it by `reference` and continue from there" not in open_memory


def test_open_memory_prompt_serializes_artifact_values() -> None:
    artifacts = [
        {
            "reference": "joined:step1",
            "intent": "join",
            "output_semantics": "joined text",
            "schema": {"type": "object"},
            "source_query_id": "q1",
            "value": {"text": "hello world"},
        }
    ]
    out = planner_prompt(artifacts, ToolSet(tools=[]), include_artifact_values=True)
    assert json.dumps(artifacts, indent=2) in out
    assert '"text": "hello world"' in out
