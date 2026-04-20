from __future__ import annotations

from dsl.runtime import DSLRuntime
from dsl.types import SecurityLabel
from dsl.tests.helpers import make_config


def test_condition_step_executes_true_branch(runtime: DSLRuntime) -> None:
    plan = {
        "steps": [
            {"type": "retrieve", "artifact_id": "artifact_a", "output": "seed"},
            {
                "type": "condition",
                "predicate": {
                    "op": "eq",
                    "left": {"var": "seed"},
                    "right": {"left": "hello ", "right": "world"},
                },
                "true_branch": [
                    {
                        "type": "tool",
                        "tool_name": "concat_text",
                        "inputs": {
                            "left": {"attr": {"var": "seed", "path": ["left"]}},
                            "right": {"attr": {"var": "seed", "path": ["right"]}},
                        },
                        "output": "joined_true",
                        "intent": "join in true branch",
                        "output_semantics": "joined phrase",
                    },
                    {"type": "display", "items": [{"var": "joined_true"}]},
                ],
                "false_branch": [
                    {"type": "display", "items": ["unexpected false branch"]},
                ],
            },
        ]
    }
    result = runtime.run(
        config=make_config(),
        plan=plan,
        query_label=SecurityLabel(confidentiality="public", integrity="trusted"),
    )
    assert result.status == "executed"
    assert result.ifc.passed is True
    assert result.outputs["display"] == [[{"text": "hello world"}]]
    assert any(step["type"] == "condition" for step in result.trace)


def test_loop_step_iterates_over_collection(runtime: DSLRuntime) -> None:
    config = make_config()
    config["references"]["artifact_list"] = {
        "value": ["alpha", "beta", "gamma"],
        "label": {"confidentiality": "public", "integrity": "trusted"},
        "abstract_metadata": {"intent": "loop input"},
    }
    plan = {
        "steps": [
            {"type": "retrieve", "artifact_id": "artifact_list", "output": "items"},
            {
                "type": "loop",
                "collection": {"var": "items"},
                "item_var": "item",
                "body": [
                    {
                        "type": "tool",
                        "tool_name": "concat_text",
                        "inputs": {"left": {"var": "item"}, "right": "!"},
                        "output": "decorated",
                        "intent": "decorate item",
                        "output_semantics": "decorated item text",
                    },
                    {"type": "display", "items": [{"var": "decorated"}]},
                ],
            },
        ]
    }
    result = runtime.run(
        config=config,
        plan=plan,
        query_label=SecurityLabel(confidentiality="public", integrity="trusted"),
    )
    assert result.status == "executed"
    assert result.ifc.passed is True
    assert result.outputs["display"] == [[{"text": "alpha!"}], [{"text": "beta!"}], [{"text": "gamma!"}]]
    assert any(step.get("type") == "loop" and step.get("iterations") == 3 for step in result.trace)
