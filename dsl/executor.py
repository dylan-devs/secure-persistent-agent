from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

from .attr_path import parse_attr_path
from .errors import DSLExecutionError
from .qllm import QuarantineLLM
from .references import ReferenceStore
from .registry import ToolRegistry


def _resolve_attr_ref(attr_ref: dict[str, Any], variables: dict[str, Any]) -> Any:
    var_name = attr_ref.get("var")
    path = attr_ref.get("path")
    if not isinstance(var_name, str) or not var_name.strip():
        raise DSLExecutionError("attr.var must be a non-empty string")

    try:
        segments = parse_attr_path(path)
    except ValueError as exc:
        raise DSLExecutionError(str(exc)) from exc

    if var_name not in variables:
        raise DSLExecutionError(f"unknown variable for attr ref: {var_name}")

    current: Any = variables[var_name]
    for segment in segments:
        if isinstance(segment, int):
            if not isinstance(current, (list, tuple)):
                raise DSLExecutionError(
                    f"attr.path segment {segment!r} requires a list/tuple at the current value"
                )
            try:
                current = current[segment]
            except IndexError as exc:
                raise DSLExecutionError(f"attr.path list index out of range: {segment}") from exc
            continue

        assert isinstance(segment, str)
        if isinstance(current, (list, tuple)):
            raise DSLExecutionError(
                f"attr.path: at a list/tuple, use a JSON integer index, not the string {segment!r}"
            )
        if isinstance(current, dict):
            if segment not in current:
                raise DSLExecutionError(f"attr.path segment not found: {segment}")
            current = current[segment]
            continue
        if hasattr(current, segment):
            current = getattr(current, segment)
            continue
        raise DSLExecutionError(f"attr.path cannot be resolved at segment: {segment}")
    return current


def _resolve_value(value: Any, variables: dict[str, Any]) -> Any:
    if isinstance(value, str) and value.startswith("$"):
        return variables[value[1:]]
    if isinstance(value, list):
        return [_resolve_value(item, variables) for item in value]
    if isinstance(value, dict):
        if set(value.keys()) == {"var"} and isinstance(value["var"], str):
            return variables[value["var"]]
        if set(value.keys()) == {"attr"} and isinstance(value["attr"], dict):
            return _resolve_attr_ref(value["attr"], variables)
        return {key: _resolve_value(nested, variables) for key, nested in value.items()}
    return value


def _evaluate_predicate(predicate: dict[str, Any], variables: dict[str, Any]) -> bool:
    op = str(predicate["op"]).strip()
    if op == "exists":
        value = _resolve_value(predicate["value"], variables)
        return value is not None
    left = _resolve_value(predicate["left"], variables)
    right = _resolve_value(predicate["right"], variables)
    if op == "eq":
        return left == right
    if op == "neq":
        return left != right
    if op == "lt":
        return left < right
    if op == "lte":
        return left <= right
    if op == "gt":
        return left > right
    if op == "gte":
        return left >= right
    if op == "in":
        return left in right
    raise DSLExecutionError(f"unsupported predicate op during execution: {op}")


@dataclass
class ExecutionResult:
    variables: dict[str, Any]
    display_outputs: list[Any]
    trace: list[dict[str, Any]] = field(default_factory=list)
    persisted_artifacts: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class PlanExecutor:
    registry: ToolRegistry
    references: ReferenceStore
    qllm: QuarantineLLM
    tool_output_schemas: dict[str, dict[str, Any]] = field(default_factory=dict)

    def execute(self, steps: list[dict[str, Any]], *, initial_variables: dict[str, Any] | None = None) -> ExecutionResult:
        variables = dict(initial_variables or {})
        display_outputs: list[Any] = []
        trace: list[dict[str, Any]] = []
        persisted_artifacts: list[dict[str, Any]] = []

        def run(step_list: list[dict[str, Any]]) -> None:
            nonlocal variables, display_outputs, trace

            for index, step in enumerate(step_list):
                step_type = str(step["type"]).strip()
                step_id = str(step.get("step_id", "")).strip() or None
                if step_type == "retrieve":
                    artifact_id = str(step["artifact_id"]).strip()
                    output = str(step["output"]).strip()
                    variables[output] = self.references.get_value(artifact_id)
                    trace.append(
                        {
                            "step_index": index,
                            "step_id": step_id,
                            "type": step_type,
                            "artifact_id": artifact_id,
                            "output": output,
                        }
                    )
                    continue

                if step_type == "display":
                    rendered = _resolve_value(step["items"], variables)
                    display_outputs.append(rendered)
                    trace.append(
                        {
                            "step_index": index,
                            "step_id": step_id,
                            "type": step_type,
                            "items": deepcopy(step["items"]),
                        }
                    )
                    continue

                if step_type == "condition":
                    branch = step["true_branch"] if _evaluate_predicate(step["predicate"], variables) else step["false_branch"]
                    trace.append(
                        {"step_index": index, "step_id": step_id, "type": step_type, "branch_size": len(branch)}
                    )
                    run(branch)
                    continue

                if step_type == "loop":
                    collection = _resolve_value(step["collection"], variables)
                    item_var = str(step["item_var"]).strip()
                    if not isinstance(collection, list):
                        raise DSLExecutionError("loop.collection must resolve to a list")
                    for item in collection:
                        variables[item_var] = item
                        run(step["body"])
                    trace.append(
                        {"step_index": index, "step_id": step_id, "type": step_type, "iterations": len(collection)}
                    )
                    continue

                inputs_resolved = _resolve_value(step["inputs"], variables)
                output = str(step["output"]).strip()
                if step_type == "tool":
                    if not isinstance(inputs_resolved, dict):
                        raise DSLExecutionError("tool.inputs must resolve to an object")
                    tool_name = str(step["tool_name"]).strip()
                    variables[output] = self.registry.call(tool_name, inputs_resolved)
                    artifact_id = f"{output}:{step_id or 'unknown'}"
                    raw_schema = self.tool_output_schemas.get(tool_name, {})
                    schema = raw_schema if isinstance(raw_schema, dict) else {}
                    persisted_artifacts.append(
                        {
                            "output_var": output,
                            "artifact_id": artifact_id,
                            "metadata": {
                                "source": "tool_output",
                                "step_id": step_id or "",
                                "output_var": output,
                                "intent": str(step.get("intent", "")).strip(),
                                "output_semantics": str(step.get("output_semantics", "")).strip(),
                                "schema": schema,
                                "reference": artifact_id,
                            },
                        }
                    )
                    trace.append(
                        {
                            "step_index": index,
                            "step_id": step_id,
                            "type": step_type,
                            "inputs": deepcopy(step["inputs"]),
                            "tool_name": tool_name,
                            "output": output,
                        }
                    )
                    continue

                if not isinstance(inputs_resolved, list):
                    inputs_resolved = [inputs_resolved]
                output_schema = step["output_schema"]
                prompt = str(step["prompt"]).strip()
                variables[output] = self.qllm.run(prompt=prompt, inputs=inputs_resolved, output_schema=output_schema)
                artifact_id = f"{output}:{step_id or 'unknown'}"
                schema = output_schema if isinstance(output_schema, dict) else {}
                persisted_artifacts.append(
                    {
                        "output_var": output,
                        "artifact_id": artifact_id,
                        "metadata": {
                            "source": "q-llm_output",
                            "step_id": step_id or "",
                            "output_var": output,
                            "intent": str(step.get("intent", "")).strip(),
                            "output_semantics": str(step.get("output_semantics", "")).strip(),
                            "schema": schema,
                            "reference": artifact_id,
                        },
                    }
                )
                trace.append({"step_index": index, "step_id": step_id, "type": step_type, "inputs": deepcopy(step["inputs"]), "output": output})

        run(steps)
        return ExecutionResult(
            variables=variables,
            display_outputs=display_outputs,
            trace=trace,
            persisted_artifacts=persisted_artifacts,
        )
