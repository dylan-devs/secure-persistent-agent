from __future__ import annotations

import pytest

from dsl.errors import IFCVerificationError
from dsl.runtime import DSLRuntime
from dsl.tests.helpers import make_config, make_references
from dsl.types import SecurityLabel


def _config_with_display_policy(*, confidentiality: str, integrity: str, references: dict | None = None) -> dict:
    config = make_config(references=references)
    config["display_policy"] = {
        "confidentiality": confidentiality,
        "integrity": integrity,
    }
    return config


def _plan_retrieve_and_display(items: list[object]) -> dict:
    return {
        "steps": [
            {"type": "retrieve", "artifact_id": "artifact_text", "output": "seed_text"},
            {"type": "display", "step_id": "show", "items": items},
        ]
    }


def test_display_allowed_refs_are_not_redacted(runtime: DSLRuntime) -> None:
    config = _config_with_display_policy(confidentiality="public", integrity="trusted")
    plan = _plan_retrieve_and_display([{"attr": {"var": "seed_text", "path": ["text"]}}])
    result = runtime.run(
        config=config,
        plan=plan,
        query_label=SecurityLabel(confidentiality="public", integrity="trusted"),
    )

    assert result.outputs["display"] == [["hello world"]]
    assert result.outputs["ifc_display_redactions"] == []
    assert result.ifc.display_redactions == []
    assert not any(row.get("type") == "ifc_display_redaction" for row in result.trace)


def test_display_disallowed_var_ref_is_redacted(runtime: DSLRuntime) -> None:
    config = _config_with_display_policy(confidentiality="public", integrity="trusted")
    plan = _plan_retrieve_and_display([{"var": "seed_text"}])
    result = runtime.run(
        config=config,
        plan=plan,
        query_label=SecurityLabel(confidentiality="internal", integrity="trusted"),
    )

    assert result.outputs["display"] == [["[REDACTED]"]]
    assert len(result.outputs["ifc_display_redactions"]) == 1
    redaction = result.outputs["ifc_display_redactions"][0]
    assert redaction["step_id"] == "show"
    assert redaction["ref"] == {"var": "seed_text"}
    assert "effective C=internal exceeds display C=public" in redaction["reason"]
    assert any(row.get("type") == "ifc_display_redaction" for row in result.trace)


def test_display_mixed_refs_in_same_step(runtime: DSLRuntime) -> None:
    references = make_references()
    references["artifact_secret"] = {
        "value": {"text": "classified"},
        "label": {"confidentiality": "internal", "integrity": "trusted"},
        "abstract_metadata": {"intent": "secret seed"},
    }
    config = _config_with_display_policy(
        confidentiality="public",
        integrity="trusted",
        references=references,
    )
    plan = {
        "steps": [
            {"type": "retrieve", "artifact_id": "artifact_text", "output": "pub_text"},
            {"type": "retrieve", "artifact_id": "artifact_secret", "output": "secret_text"},
            {
                "type": "display",
                "items": [
                    "prefix",
                    {"attr": {"var": "pub_text", "path": ["text"]}},
                    {"attr": {"var": "secret_text", "path": ["text"]}},
                ],
            },
        ]
    }

    result = runtime.run(
        config=config,
        plan=plan,
        query_label=SecurityLabel(confidentiality="public", integrity="trusted"),
    )

    assert result.outputs["display"] == [["prefix", "hello world", "[REDACTED]"]]
    assert len(result.outputs["ifc_display_redactions"]) == 1


def test_display_nested_refs_preserve_structure(runtime: DSLRuntime) -> None:
    references = make_references()
    references["artifact_secret"] = {
        "value": {"text": "classified"},
        "label": {"confidentiality": "internal", "integrity": "trusted"},
        "abstract_metadata": {"intent": "secret seed"},
    }
    config = _config_with_display_policy(
        confidentiality="public",
        integrity="trusted",
        references=references,
    )
    plan = {
        "steps": [
            {"type": "retrieve", "artifact_id": "artifact_text", "output": "pub_text"},
            {"type": "retrieve", "artifact_id": "artifact_secret", "output": "secret_text"},
            {
                "type": "display",
                "items": [
                    {
                        "visible": {"attr": {"var": "pub_text", "path": ["text"]}},
                        "nested": [{"attr": {"var": "secret_text", "path": ["text"]}}, {"literal": 1}],
                    }
                ],
            },
        ]
    }

    result = runtime.run(
        config=config,
        plan=plan,
        query_label=SecurityLabel(confidentiality="public", integrity="trusted"),
    )

    assert result.outputs["display"] == [[{"visible": "hello world", "nested": ["[REDACTED]", {"literal": 1}]}]]
    assert len(result.outputs["ifc_display_redactions"]) == 1


def test_display_disallowed_attr_ref_is_redacted(runtime: DSLRuntime) -> None:
    references = make_references()
    references["artifact_profile"] = {
        "value": {"profile": {"name": "Ada"}},
        "label": {"confidentiality": "internal", "integrity": "trusted"},
        "abstract_metadata": {"intent": "profile"},
    }
    config = _config_with_display_policy(
        confidentiality="public",
        integrity="trusted",
        references=references,
    )
    plan = {
        "steps": [
            {"type": "retrieve", "artifact_id": "artifact_profile", "output": "profile"},
            {"type": "display", "items": [{"attr": {"var": "profile", "path": ["profile", "name"]}}]},
        ]
    }

    result = runtime.run(
        config=config,
        plan=plan,
        query_label=SecurityLabel(confidentiality="public", integrity="trusted"),
    )

    assert result.outputs["display"] == [["[REDACTED]"]]
    assert len(result.outputs["ifc_display_redactions"]) == 1
    assert result.outputs["ifc_display_redactions"][0]["ref"] == {
        "attr": {"var": "profile", "path": ["profile", "name"]}
    }


def test_non_display_ifc_violations_still_fail(runtime: DSLRuntime) -> None:
    config = _config_with_display_policy(confidentiality="secret", integrity="untrusted")
    config["tool_policies"]["concat_text"]["input"]["confidentiality"] = "public"
    with pytest.raises(IFCVerificationError):
        runtime.run(
            config=config,
            plan={
                "steps": [
                    {"type": "retrieve", "artifact_id": "artifact_a", "output": "seed"},
                    {
                        "type": "tool",
                        "tool_name": "concat_text",
                        "inputs": {
                            "left": {"attr": {"var": "seed", "path": ["left"]}},
                            "right": {"attr": {"var": "seed", "path": ["right"]}},
                        },
                        "output": "joined",
                        "intent": "build phrase",
                        "output_semantics": "phrase value",
                    },
                ]
            },
            query_label=SecurityLabel(confidentiality="internal", integrity="trusted"),
        )


def test_display_redaction_follows_display_policy_not_query_label(runtime: DSLRuntime) -> None:
    plan = _plan_retrieve_and_display([{"attr": {"var": "seed_text", "path": ["text"]}}])
    query_label = SecurityLabel(confidentiality="internal", integrity="trusted")

    allow_config = _config_with_display_policy(confidentiality="secret", integrity="trusted")
    allow_result = runtime.run(
        config=allow_config,
        plan=plan,
        query_label=query_label,
    )
    assert allow_result.outputs["display"] == [["hello world"]]

    redact_config = _config_with_display_policy(confidentiality="public", integrity="trusted")
    redact_result = runtime.run(
        config=redact_config,
        plan=plan,
        query_label=query_label,
    )
    assert redact_result.outputs["display"] == [["[REDACTED]"]]


def test_display_literal_in_secret_control_flow_is_redacted(runtime: DSLRuntime) -> None:
    references = make_references()
    references["artifact_secret"] = {
        "value": {"text": "classified"},
        "label": {"confidentiality": "internal", "integrity": "trusted"},
        "abstract_metadata": {"intent": "secret seed"},
    }
    config = _config_with_display_policy(
        confidentiality="public",
        integrity="trusted",
        references=references,
    )
    plan = {
        "steps": [
            {"type": "retrieve", "artifact_id": "artifact_secret", "output": "secret_text"},
            {
                "type": "condition",
                "predicate": {
                    "op": "exists",
                    "value": {"attr": {"var": "secret_text", "path": ["text"]}},
                },
                "true_branch": [{"type": "display", "items": [True]}],
                "false_branch": [{"type": "display", "items": [False]}],
            },
        ]
    }

    result = runtime.run(
        config=config,
        plan=plan,
        query_label=SecurityLabel(confidentiality="public", integrity="trusted"),
    )

    assert result.outputs["display"] == [["[REDACTED]"]]
    redactions = result.outputs["ifc_display_redactions"]
    assert len(redactions) == 2
    assert {entry["ref"] for entry in redactions} == {True, False}
    assert all("effective C=internal exceeds display C=public" in entry["reason"] for entry in redactions)
