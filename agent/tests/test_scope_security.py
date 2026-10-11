"""Scope regressions through planning, validation, IFC, execution and persistence."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
from typing import Any

import pytest

from agent import Agent
from agent.abstract_tools import ToolSet
from agent.persistence import InMemoryPersistence
from dsl.types import SecurityLabel


PUBLIC = SecurityLabel("public", "trusted")
SECRET = SecurityLabel("secret", "untrusted")
TEXT_SCHEMA = {
    "type": "object", "properties": {"text": {"type": "string"}},
    "required": ["text"], "additionalProperties": False,
}


class _Planner:
    def __init__(self, plans: list[dict[str, Any]]) -> None:
        self.plans = deepcopy(plans)

    def generate(self, *args: Any, **kwargs: Any) -> str:
        return json.dumps(self.plans.pop(0))


class _QLLM:
    def generate_structured(self, *, prompt, inputs, output_schema, config):
        return {"text": inputs[0]}


@pytest.fixture
def make_agent(tmp_path: Path):
    def make(plans: list[dict[str, Any]]):
        calls: list[str] = []

        def high():
            calls.append("high")
            return {"text": "SECRET"}

        def low():
            calls.append("low")
            return {"text": "public"}

        policies = {
            "high": {"input": vars(SECRET), "output": vars(SECRET)},
            "low": {"input": vars(SECRET), "output": vars(PUBLIC)},
        }
        config_path = tmp_path / "ifc.json"
        config_path.write_text(json.dumps({
            "lattice": {
                "confidentiality": {
                    "labels": ["public", "secret"], "flows_to": [["public", "secret"]],
                },
                "integrity": {
                    "labels": ["untrusted", "trusted"], "flows_to": [["untrusted", "trusted"]],
                },
            },
            "tool_policies": policies,
            "query_label": vars(PUBLIC), "display_policy": vars(PUBLIC),
        }), encoding="utf-8")
        tools = ToolSet.from_dict({"tools": [
            {"name": name, "description": name,
             "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
             "output_schema": TEXT_SCHEMA}
            for name in policies
        ]})
        persistence = InMemoryPersistence()
        persistence.put("secret_ref", "SECRET", label=SECRET)
        persistence.put("secret_list", ["FIRST", "LAST"], label=SECRET)
        persistence.put("public_ref", "public", label=PUBLIC)
        persistence.put("guard", True, label=SECRET)
        agent = Agent(
            model=_Planner(plans), concrete_tools=tools,
            tool_implementations={"high": high, "low": low},
            persistence=persistence, ifc_config_path=str(config_path), mode="concrete",
            qllm_client=_QLLM(),
        )
        return agent, calls

    return make


def _retrieve(artifact: str, output: str) -> dict:
    return {"type": "retrieve", "artifact_id": artifact, "output": output}


def _display(variable: str, *, text: bool = False) -> dict:
    ref = {"attr": {"var": variable, "path": ["text"]}} if text else {"var": variable}
    return {"type": "display", "items": [ref]}


def _output(kind: str, *, high: bool, step_id: str, output: str = "x") -> list[dict]:
    base = {
        "type": kind, "step_id": step_id, "output": output,
        "intent": "scope regression", "output_semantics": "text object",
    }
    if kind == "tool":
        return [{**base, "tool_name": "high" if high else "low", "inputs": {}}]
    inputs = [{"var": "source"}] if high else ["public"]
    steps = [_retrieve("secret_ref", "source")] if high else []
    return [*steps, {**base, "inputs": inputs, "prompt": "echo text", "output_schema": TEXT_SCHEMA}]


def _branch(kind: str, selected: bool = True) -> dict:
    return {
        "type": "condition", "predicate": {"op": "eq", "left": True, "right": selected},
        "true_branch": _output(kind, high=True, step_id="high0001"),
        "false_branch": _output(kind, high=False, step_id="low00001"),
    }


@pytest.mark.parametrize("kind", ["tool", "q-llm"])
@pytest.mark.parametrize("selected", [True, False])
def test_branch_persistence_uses_selected_steps_value_and_label(make_agent, kind, selected):
    step_id = "high0001" if selected else "low00001"
    agent, calls = make_agent([
        {"steps": [_branch(kind, selected)]},
        {"steps": [_retrieve(f"x:{step_id}", "saved"), _display("saved", text=True)]},
    ])
    first = agent.run("Produce branch output")
    assert first.status == "executed", first.error
    artifact = agent.persistence.get(f"x:{step_id}")
    assert artifact.value == {"text": "SECRET" if selected else "public"}
    assert artifact.label == (SECRET if selected else PUBLIC)
    assert not agent.persistence.has(f"x:{'low00001' if selected else 'high0001'}")
    runtime_result = agent._executor.last_runtime_result
    assert runtime_result is not None
    assert "x" not in runtime_result.outputs["variables"]
    assert "x" not in runtime_result.ifc.labels
    assert runtime_result.ifc.step_output_labels["high0001"] == SECRET
    assert runtime_result.ifc.step_output_labels["low00001"] == PUBLIC
    second = agent.run("Display saved output")
    assert second.status == "executed", second.error
    assert second.display == [["[REDACTED]" if selected else "public"]]
    assert calls == (["high" if selected else "low"] if kind == "tool" else [])


@pytest.mark.parametrize("kind", ["tool", "q-llm"])
def test_later_outer_binding_cannot_replace_branch_artifact(make_agent, kind):
    agent, _ = make_agent([{"steps": [
        _branch(kind), *_output(kind, high=False, step_id="outer001"), _display("x", text=True),
    ]}])
    result = agent.run("Reuse a local name in the outer scope")
    assert result.status == "executed", result.error
    assert result.display == [["public"]]
    secret = agent.persistence.get("x:high0001")
    public = agent.persistence.get("x:outer001")
    assert (secret.value, secret.label) == ({"text": "SECRET"}, SECRET)
    assert (public.value, public.label) == ({"text": "public"}, PUBLIC)


@pytest.mark.parametrize("kind", ["tool", "q-llm"])
def test_secret_guard_taints_both_branch_outputs(make_agent, kind):
    condition = _branch(kind)
    condition["predicate"] = {"op": "eq", "left": {"var": "guard_value"}, "right": True}
    agent, _ = make_agent([{"steps": [_retrieve("guard", "guard_value"), condition]}])
    result = agent.run("Produce guarded output")
    assert result.status == "executed", result.error
    runtime_result = agent._executor.last_runtime_result
    assert runtime_result is not None
    assert runtime_result.ifc.step_output_labels["low00001"] == SECRET
    assert agent.persistence.get("x:high0001").label == SECRET


@pytest.mark.parametrize("body", [
    [],
    [{"type": "loop", "collection": [], "item_var": "item", "body": []}],
    _output("tool", high=False, step_id="body0001", output="item"),
    _output("q-llm", high=False, step_id="body0001", output="item"),
    [_retrieve("public_ref", "item")],
])
def test_loop_item_cannot_shadow_or_be_reassigned(make_agent, body):
    steps = [_retrieve("secret_list", "items")]
    if not body:
        steps.append(_retrieve("public_ref", "item"))
    steps.append({"type": "loop", "collection": {"var": "items"}, "item_var": "item", "body": body})
    agent, calls = make_agent([{"steps": steps}])
    result = agent.run("Reject invalid loop binding")
    assert result.status == "validation_failed", result.error
    assert calls == []


@pytest.mark.parametrize("empty", [True, False])
def test_loop_locals_do_not_escape_or_replace_outer_bindings(make_agent, empty):
    collection = [] if empty else {"var": "items"}
    agent, _ = make_agent([{"steps": [
        _retrieve("public_ref", "x"), _retrieve("secret_list", "items"),
        {"type": "loop", "collection": collection, "item_var": "item", "body": [_display("item")]},
        _display("x"),
    ]}])
    result = agent.run("Display scoped loop values")
    assert result.status == "executed", result.error
    assert result.display == ([["public"]] if empty else [["[REDACTED]"], ["[REDACTED]"], ["public"]])
    runtime_result = agent._executor.last_runtime_result
    assert runtime_result is not None
    assert runtime_result.outputs["variables"]["x"] == "public"
    assert runtime_result.ifc.labels["x"] == PUBLIC
    assert "item" not in runtime_result.outputs["variables"]
    assert "item" not in runtime_result.ifc.labels


def test_loop_artifacts_keep_iteration_values_and_scoped_labels(make_agent):
    agent, _ = make_agent([{"steps": [
        _retrieve("secret_list", "items"),
        {"type": "loop", "collection": {"var": "items"}, "item_var": "item", "body": [{
            "type": "q-llm", "step_id": "body0001", "inputs": [{"var": "item"}],
            "prompt": "echo", "output_schema": TEXT_SCHEMA, "output": "x",
            "intent": "echo item", "output_semantics": "text object",
        }]},
        *_output("tool", high=False, step_id="outer001"),
    ]}])
    result = agent.run("Persist loop results then reuse the local name")
    assert result.status == "executed", result.error
    runtime_result = agent._executor.last_runtime_result
    assert runtime_result is not None
    snapshots = runtime_result.outputs["persisted_artifacts"]
    assert [row["value"] for row in snapshots] == [
        {"text": "FIRST"}, {"text": "LAST"}, {"text": "public"},
    ]
    # The existing artifact-ID contract retains the last invocation of a loop step.
    saved = agent.persistence.get("x:body0001")
    assert (saved.value, saved.label) == ({"text": "LAST"}, SECRET)
    assert agent.persistence.get("x:outer001").label == PUBLIC


@pytest.mark.parametrize("kind", ["tool", "q-llm"])
@pytest.mark.parametrize("scopes", [
    ("condition", "condition"),
    ("condition", "loop"),
    ("loop", "condition"),
    ("loop", "loop"),
    ("loop", "condition", "loop", "condition"),
])
def test_nested_scopes_inherit_security_context_and_restore_outer_scope(make_agent, kind, scopes):
    body = [*_output(kind, high=False, step_id="leaf0001"), _display("x", text=True)]
    for depth, scope in reversed(list(enumerate(scopes))):
        if scope == "condition":
            # Only the outermost condition uses a secret guard. Inner literal
            # conditions must still inherit any enclosing secret context.
            predicate = {
                "op": "eq", "left": {"var": "guard_value"} if depth == 0 else True, "right": True,
            }
            body = [{"type": "condition", "predicate": predicate,
                     "true_branch": body, "false_branch": []}]
        else:
            body = [{"type": "loop", "collection": {"var": "items"},
                     "item_var": f"item_{depth}", "body": body}]
    agent, calls = make_agent([{"steps": [
        _retrieve("guard", "guard_value"), _retrieve("secret_list", "items"),
        *body, *_output(kind, high=False, step_id="outer001"), _display("x", text=True),
    ]}])
    result = agent.run("Execute nested scopes")
    assert result.status == "executed", result.error
    iterations = 2 ** scopes.count("loop")
    assert result.display == [["[REDACTED]"]] * iterations + [["public"]]
    runtime_result = agent._executor.last_runtime_result
    assert runtime_result is not None
    assert runtime_result.ifc.step_output_labels["leaf0001"] == SECRET
    assert runtime_result.ifc.step_output_labels["outer001"] == PUBLIC
    assert runtime_result.ifc.labels["x"] == PUBLIC
    assert runtime_result.outputs["variables"]["x"] == {"text": "public"}
    assert all(f"item_{depth}" not in runtime_result.outputs["variables"] for depth in range(len(scopes)))
    assert all(f"item_{depth}" not in runtime_result.ifc.labels for depth in range(len(scopes)))
    local = agent.persistence.get("x:leaf0001")
    outer = agent.persistence.get("x:outer001")
    assert (local.value, local.label) == ({"text": "public"}, SECRET)
    assert (outer.value, outer.label) == ({"text": "public"}, PUBLIC)
    assert calls == (["low"] * (iterations + 1) if kind == "tool" else [])


@pytest.mark.parametrize("kind", ["tool", "q-llm"])
@pytest.mark.parametrize("selected", [True, False])
def test_nested_branches_preserve_selected_output_label_across_scope_exit(make_agent, kind, selected):
    outer = {
        "type": "condition", "predicate": {"op": "eq", "left": True, "right": True},
        "true_branch": [_branch(kind, selected), *_output(kind, high=False, step_id="parent01")],
        "false_branch": [],
    }
    selected_id = "high0001" if selected else "low00001"
    agent, _ = make_agent([
        {"steps": [outer]},
        {"steps": [_retrieve(f"x:{selected_id}", "saved"), _display("saved", text=True)]},
    ])
    first = agent.run("Execute nested branches with a reused local name")
    assert first.status == "executed", first.error
    local = agent.persistence.get(f"x:{selected_id}")
    parent = agent.persistence.get("x:parent01")
    assert (local.value, local.label) == ({"text": "SECRET" if selected else "public"}, SECRET if selected else PUBLIC)
    assert (parent.value, parent.label) == ({"text": "public"}, PUBLIC)
    runtime_result = agent._executor.last_runtime_result
    assert runtime_result is not None
    assert "x" not in runtime_result.outputs["variables"]
    assert "x" not in runtime_result.ifc.labels
    second = agent.run("Display saved nested output")
    assert second.status == "executed", second.error
    assert second.display == [["[REDACTED]" if selected else "public"]]


@pytest.mark.parametrize("local", ["inner", "item"])
def test_nested_scope_locals_cannot_be_read_after_scope_exit(make_agent, local):
    condition = {
        "type": "condition", "predicate": {"op": "eq", "left": True, "right": True},
        "true_branch": [_retrieve("public_ref", "inner")], "false_branch": [],
    }
    loop = {"type": "loop", "collection": [1], "item_var": "item", "body": [condition]}
    if local == "inner":
        loop["body"].append(_display("inner"))
        steps = [loop]
    else:
        steps = [loop, _display("item")]
    agent, calls = make_agent([{"steps": steps}])
    result = agent.run("Reject escaped nested local")
    assert result.status == "validation_failed", result.error
    assert calls == []


def test_inner_loop_reads_outer_item_and_preserves_it_on_exit(make_agent):
    def echo(step_id, ref):
        return {
            "type": "q-llm", "step_id": step_id, "inputs": [ref],
            "prompt": "echo", "output_schema": TEXT_SCHEMA, "output": "x",
            "intent": "read nested item", "output_semantics": "text object",
        }

    inner = {
        "type": "loop", "collection": {"var": "group"}, "item_var": "element",
        "body": [echo("inner001", {"var": "element"})],
    }
    outer = {
        "type": "loop", "collection": {"var": "groups"}, "item_var": "group",
        "body": [inner, echo("parent01", {"attr": {"var": "group", "path": [0]}})],
    }
    agent, _ = make_agent([{"steps": [_retrieve("nested_list", "groups"), outer]}])
    agent.persistence.put("nested_list", [["FIRST", "SECOND"], ["THIRD"]], label=SECRET)
    result = agent.run("Read enclosing item before and after an inner loop")
    assert result.status == "executed", result.error
    runtime_result = agent._executor.last_runtime_result
    assert runtime_result is not None
    snapshots = runtime_result.outputs["persisted_artifacts"]
    assert [row["value"]["text"] for row in snapshots] == ["FIRST", "SECOND", "FIRST", "THIRD", "THIRD"]
    assert runtime_result.ifc.step_output_labels["inner001"] == SECRET
    assert runtime_result.ifc.step_output_labels["parent01"] == SECRET
    assert set(runtime_result.outputs["variables"]) == {"groups"}
    assert not {"group", "element", "x"} & runtime_result.ifc.labels.keys()
