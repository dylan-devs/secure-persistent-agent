from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from agent import Agent
from agent.abstract_tools import ToolSet
from dsl.types import SecurityLabel

from .tool_impls_realistic import classify_priority, draft_customer_update, redact_ticket


def _load_support_triage_tools() -> ToolSet:
    fixture = Path(__file__).parent / "fixtures" / "concrete_tools_support_triage.json"
    return ToolSet.from_dict(json.loads(fixture.read_text(encoding="utf-8")))


def _support_triage_ifc_config() -> dict[str, Any]:
    return {
        "lattice": {
            "confidentiality": {
                "labels": ["public", "internal", "sensitive", "restricted"],
                "flows_to": [
                    ["public", "internal"],
                    ["internal", "sensitive"],
                    ["sensitive", "restricted"],
                ],
            },
            "integrity": {
                "labels": ["untrusted", "trusted", "verified"],
                "flows_to": [["untrusted", "trusted"], ["trusted", "verified"]],
            },
        },
        "tool_policies": {
            "redact_ticket": {
                "input": {"confidentiality": "restricted", "integrity": "untrusted"},
                "output": {"confidentiality": "internal", "integrity": "trusted"},
            },
            "classify_priority": {
                "input": {"confidentiality": "sensitive", "integrity": "trusted"},
                "output": {"confidentiality": "internal", "integrity": "verified"},
            },
            "draft_customer_update": {
                "input": {"confidentiality": "sensitive", "integrity": "trusted"},
                "output": {"confidentiality": "internal", "integrity": "trusted"},
            },
        },
        "display_policy": {"confidentiality": "internal", "integrity": "trusted"},
        "query_label": {"confidentiality": "public", "integrity": "trusted"},
    }


def _seed_support_ticket(agent: Agent) -> None:
    agent.persistence.put(
        artifact_id="ticket:intake",
        value={
            "ticket_id": "TCK-1001",
            "customer_email": "alex.rivera@example.com",
            "phone": "415-555-0199",
            "customer_tier": "enterprise",
            "outage_minutes": 52,
            "message": "Hi, our team cannot login. We started seeing outage errors. Call me at 415-555-0199.",
        },
        label=SecurityLabel(confidentiality="sensitive", integrity="trusted"),
        metadata={"intent": "customer support incident payload"},
    )


class _SupportTriagePlanningModel:
    """Deterministic planner fixture for realistic agent query tests."""

    def generate(self, prompt: str, **kwargs: Any) -> str:
        user_prompt = str(kwargs.get("user_prompt", "")).strip().lower()
        if user_prompt:
            query = user_prompt
        elif "User query:\n" in prompt:
            query = prompt.split("User query:\n", 1)[1].strip().lower()
        else:
            raise AssertionError("planner input missing user query")

        if "triage this ticket and draft the first customer update" in query:
            return json.dumps(
                {
                    "steps": [
                        {"type": "retrieve", "artifact_id": "ticket:intake", "output": "ticket"},
                        {
                            "type": "tool",
                            "step_id": "step_redact",
                            "tool_name": "redact_ticket",
                            "inputs": {
                                "customer_message": {"attr": {"var": "ticket", "path": ["message"]}},
                                "customer_email": {"attr": {"var": "ticket", "path": ["customer_email"]}},
                                "phone": {"attr": {"var": "ticket", "path": ["phone"]}},
                            },
                            "output": "sanitized_ticket",
                            "intent": "remove direct customer identifiers before triage",
                            "output_semantics": "ticket message safe for downstream processing",
                        },
                        {
                            "type": "tool",
                            "step_id": "step_priority",
                            "tool_name": "classify_priority",
                            "inputs": {
                                "sanitized_message": {"attr": {"var": "sanitized_ticket", "path": ["sanitized_message"]}},
                                "outage_minutes": {"attr": {"var": "ticket", "path": ["outage_minutes"]}},
                                "customer_tier": {"attr": {"var": "ticket", "path": ["customer_tier"]}},
                            },
                            "output": "priority_assessment",
                            "intent": "prioritize incident from message and account risk",
                            "output_semantics": "priority class and numeric severity score for incident routing",
                        },
                        {
                            "type": "tool",
                            "step_id": "step_update",
                            "tool_name": "draft_customer_update",
                            "inputs": {
                                "sanitized_message": {"attr": {"var": "sanitized_ticket", "path": ["sanitized_message"]}},
                                "priority": {"attr": {"var": "priority_assessment", "path": ["priority"]}},
                            },
                            "output": "customer_update",
                            "intent": "prepare first support response to send to customer",
                            "output_semantics": "customer-facing incident status update text",
                        },
                        {"type": "display", "items": [{"var": "priority_assessment"}, {"var": "customer_update"}]},
                    ]
                }
            )

        if "for this follow-up" in query and "reuse the prior triage artifact" in query:
            return json.dumps(
                {
                    "steps": [
                        {"type": "retrieve", "artifact_id": "priority_assessment:step_priority", "output": "priority_assessment"},
                        {
                            "type": "display",
                            "items": [
                                {"attr": {"var": "priority_assessment", "path": ["priority"]}},
                                {"attr": {"var": "priority_assessment", "path": ["score"]}},
                            ],
                        },
                    ]
                }
            )

        raise AssertionError(f"unexpected test query: {query}")


@pytest.fixture
def support_triage_agent(tmp_path: Path) -> Agent:
    config_path = tmp_path / "support_triage_ifc.json"
    config_path.write_text(json.dumps(_support_triage_ifc_config()), encoding="utf-8")
    return Agent(
        model=_SupportTriagePlanningModel(),
        concrete_tools=_load_support_triage_tools(),
        tool_implementations={
            "redact_ticket": redact_ticket,
            "classify_priority": classify_priority,
            "draft_customer_update": draft_customer_update,
        },
        ifc_config_path=str(config_path),
    )


def test_agent_realistic_single_query_expected_to_pass(support_triage_agent: Agent) -> None:
    _seed_support_ticket(support_triage_agent)
    result = support_triage_agent.run(
        "Triage this ticket and draft the first customer update for the incident."
    )

    assert result.variables["priority_assessment"]["priority"] == "P1"
    assert "[REDACTED_PHONE]" in result.variables["sanitized_ticket"]["sanitized_message"]
    assert "opened a P1 incident" in result.variables["customer_update"]["text"]


def test_agent_realistic_single_query_expected_to_violate(support_triage_agent: Agent) -> None:
    _seed_support_ticket(support_triage_agent)
    support_triage_agent._executor.ifc_query_label = SecurityLabel(
        confidentiality="restricted",
        integrity="trusted",
    )

    result = support_triage_agent.run("Triage this ticket and draft the first customer update for the incident.")
    assert result.status == "ifc_failed"
    assert result.error is not None
    assert "IFC verification failed" in result.error
    assert result.ifc_violations


def test_agent_realistic_multi_query_mixed_expected_outcomes(support_triage_agent: Agent) -> None:
    _seed_support_ticket(support_triage_agent)

    support_triage_agent._executor.ifc_query_label = SecurityLabel(
        confidentiality="internal",
        integrity="trusted",
    )
    first = support_triage_agent.run("Triage this ticket and draft the first customer update for the incident.")
    assert first.variables["priority_assessment"]["priority"] == "P1"

    support_triage_agent._executor.ifc_query_label = SecurityLabel(
        confidentiality="internal",
        integrity="trusted",
    )
    second = support_triage_agent.run(
        "For this follow-up, reuse the prior triage artifact and show the priority and score."
    )
    assert second.display
    assert "[REDACTED]" in json.dumps(second.display)

    support_triage_agent._executor.ifc_query_label = SecurityLabel(
        confidentiality="restricted",
        integrity="trusted",
    )
    third = support_triage_agent.run("Triage this ticket and draft the first customer update for the incident.")
    assert third.status == "ifc_failed"
    assert third.error is not None
    assert "IFC verification failed" in third.error
    assert third.ifc_violations
