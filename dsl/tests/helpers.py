from __future__ import annotations

from copy import deepcopy


def make_linear_lattice() -> dict:
    return {
        "confidentiality": {
            "labels": ["public", "internal", "secret"],
            "flows_to": [["public", "internal"], ["internal", "secret"]],
        },
        "integrity": {
            "labels": ["untrusted", "trusted", "verified"],
            "flows_to": [["untrusted", "trusted"], ["trusted", "verified"]],
        },
    }


def make_non_linear_confidentiality_lattice() -> dict:
    lattice = make_linear_lattice()
    lattice["confidentiality"] = {
        "labels": ["public", "hr", "finance", "internal", "secret"],
        "flows_to": [
            ["public", "hr"],
            ["public", "finance"],
            ["hr", "internal"],
            ["finance", "internal"],
            ["internal", "secret"],
        ],
    }
    return lattice


def make_tool_policies() -> dict:
    return {
        "concat_text": {
            "input": {"confidentiality": "internal", "integrity": "untrusted"},
            "output": {"confidentiality": "internal", "integrity": "trusted"},
        },
        "uppercase_text": {
            "input": {"confidentiality": "secret", "integrity": "untrusted"},
            "output": {"confidentiality": "secret", "integrity": "trusted"},
        },
    }


def make_tool_registry() -> dict:
    return {
        "concat_text": "dsl.tests.tool_impls:concat_text",
        "uppercase_text": "dsl.tests.tool_impls:uppercase_text",
    }


def make_references() -> dict:
    return {
        "artifact_a": {
            "value": {"left": "hello ", "right": "world"},
            "label": {"confidentiality": "public", "integrity": "trusted"},
            "abstract_metadata": {"intent": "seed"},
        },
        "artifact_text": {
            "value": {"text": "hello world"},
            "label": {"confidentiality": "public", "integrity": "trusted"},
            "abstract_metadata": {"intent": "seed text"},
        },
    }


def make_config(
    *,
    lattice: dict | None = None,
    tool_policies: dict | None = None,
    tool_registry: dict | None = None,
    references: dict | None = None,
) -> dict:
    return {
        "lattice": deepcopy(lattice) if lattice is not None else make_linear_lattice(),
        "tool_policies": deepcopy(tool_policies) if tool_policies is not None else make_tool_policies(),
        "display_policy": {
            "confidentiality": "secret",
            "integrity": "untrusted",
        },
        "tool_registry": deepcopy(tool_registry) if tool_registry is not None else make_tool_registry(),
        "quarantine_llm": {
            "provider": "fake",
            "model": "fake-model",
            "enforce_output_schema": True,
        },
        "references": deepcopy(references) if references is not None else make_references(),
    }


def plan_concat_with_qllm_and_display() -> dict:
    return {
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
            {
                "type": "q-llm",
                "inputs": [{"var": "joined"}],
                "prompt": "summarize",
                "output_schema": {
                    "type": "object",
                    "properties": {"summary": {"type": "string"}},
                    "required": ["summary"],
                },
                "output": "summary",
                "intent": "create summary",
                "output_semantics": "summary for user",
            },
            {"type": "display", "items": [{"var": "summary"}]},
        ]
    }


def plan_uppercase_display() -> dict:
    return {
        "steps": [
            {"type": "retrieve", "artifact_id": "artifact_text", "output": "seed_text"},
            {
                "type": "tool",
                "tool_name": "uppercase_text",
                "inputs": {"text": {"attr": {"var": "seed_text", "path": ["text"]}}},
                "output": "upper",
                "intent": "normalize casing",
                "output_semantics": "uppercase text",
            },
            {"type": "display", "items": [{"var": "upper"}]},
        ]
    }
