from __future__ import annotations

import json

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
    assert "**Reuse policy.**" in out
    assert "Artifact **values are never shown**" in out
    assert "decide reuse from metadata only" in out


def test_planner_prompt_prior_queries_mentions_deictic_followups() -> None:
    prior = [
        {
            "query_id": "q1",
            "query": "open the bill",
            "produced_artifacts": ["bill_text:abc"],
        }
    ]
    out = planner_prompt(None, ToolSet(tools=[]), prior_queries=prior)
    assert 'Resolve underspecified follow-ups' in out
    assert '"that bill"' in out
