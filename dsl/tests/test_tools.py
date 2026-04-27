from __future__ import annotations

from dsl.parser import parse_plan
from dsl.tools import collect_tool_step_names, iter_tool_names


def _nested_plan_dict() -> dict:
    return {
        "steps": [
            {"type": "retrieve", "artifact_id": "a1", "output": "seed"},
            {
                "type": "condition",
                "predicate": {"op": "exists", "value": {"var": "seed"}},
                "true_branch": [
                    {
                        "type": "tool",
                        "tool_name": "search_calendar_events",
                        "inputs": {},
                        "output": "events",
                    }
                ],
                "false_branch": [
                    {
                        "type": "loop",
                        "collection": [],
                        "item_var": "item",
                        "body": [
                            {
                                "type": "tool",
                                "tool_name": "search_emails",
                                "inputs": {},
                                "output": "emails",
                            }
                        ],
                    }
                ],
            },
        ]
    }


def test_collect_tool_step_names_walks_raw_plan_branches() -> None:
    assert collect_tool_step_names(_nested_plan_dict()) == {
        "search_calendar_events",
        "search_emails",
    }


def test_iter_tool_names_walks_typed_plan_branches_in_order() -> None:
    plan = parse_plan(_nested_plan_dict())

    assert list(iter_tool_names(plan)) == ["search_calendar_events", "search_emails"]
