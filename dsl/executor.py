from __future__ import annotations

import inspect
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

from jsonschema import exceptions as jsonschema_exceptions
from jsonschema import validators as jsonschema_validators

from .attr_path import parse_attr_path
from .mapping_sandbox import get_mapping_exec_globals
from .errors import (
    AbstractToolInputSchemaError,
    AbstractToolOutputSchemaError,
    ConcreteToolInputSchemaError,
    ConcreteToolOutputSchemaError,
    DSLExecutionError,
    QLLMExecutionError,
    SchemaValidationError,
    ToolExecutionError,
    ToolMappingInputError,
    ToolMappingOutputError,
)
from .qllm import QuarantineLLM
from .references import ReferenceStore
from .registry import ToolRegistry
from .types import DSLPlan, PlanStep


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
    concrete_tool_input_schemas: dict[str, dict[str, Any]] = field(default_factory=dict)
    concrete_tool_output_schemas: dict[str, dict[str, Any]] = field(default_factory=dict)
    abstract_tool_input_schemas: dict[str, dict[str, Any]] = field(default_factory=dict)
    abstract_tool_output_schemas: dict[str, dict[str, Any]] = field(default_factory=dict)
    planning_mode: str = "concrete"
    tool_mapping_registry: dict[str, dict[str, Any]] = field(default_factory=dict)

    def _validate_schema(
        self,
        *,
        tool_name: str,
        step_id: str | None,
        schema: dict[str, Any],
        value: Any,
        error_cls: type[SchemaValidationError],
        context: str,
    ) -> None:
        if not schema:
            return
        try:
            validator_cls = jsonschema_validators.validator_for(schema)
            validator_cls.check_schema(schema)
            validator = validator_cls(schema)
            errors = sorted(validator.iter_errors(value), key=lambda error: str(list(error.path)))
        except jsonschema_exceptions.SchemaError as exc:
            raise DSLExecutionError(f"invalid configured schema for {context} ({tool_name}): {exc.message}") from exc
        if not errors:
            return
        validation_errors: list[str] = []
        for error in errors:
            path_tokens = [str(token) for token in error.path]
            path = "$" if not path_tokens else "$." + ".".join(path_tokens)
            validation_errors.append(f"{path}: {error.message}")
        raise error_cls(
            f"{context} schema validation failed for '{tool_name}' at step '{step_id or 'unknown'}'",
            tool_name=tool_name,
            step_id=step_id,
            schema=schema,
            value=value,
            validation_errors=validation_errors,
        )

    def _compile_mapping_func(self, code: str, func_name: str) -> Any:
        namespace: dict[str, Any] = {}
        # See dsl.mapping_sandbox for the whitelisted set (also mirrored in the tool-mapper prompt).
        safe_globals = {**get_mapping_exec_globals()}
        try:
            exec(code, safe_globals, namespace)
        except Exception as exc:  # noqa: BLE001
            raise DSLExecutionError(f"failed to compile mapping function '{func_name}': {exc}") from exc
        fn = namespace.get(func_name) or safe_globals.get(func_name)
        if not callable(fn):
            raise DSLExecutionError(f"mapping code must define callable '{func_name}'")
        return fn

    def _resolve_tool_mapping(self, tool_name: str) -> tuple[str, dict[str, Any]]:
        if self.planning_mode != "abstract":
            return tool_name, {}
        mapping = self.tool_mapping_registry.get(tool_name, {})
        if not isinstance(mapping, dict):
            raise DSLExecutionError(f"tool mapping entry must be object for '{tool_name}'")
        concrete_tool = str(mapping.get("concrete_tool", "")).strip()
        if not concrete_tool:
            raise DSLExecutionError(f"missing concrete tool mapping for abstract tool '{tool_name}'")
        return concrete_tool, mapping

    def _map_tool_inputs(
        self,
        *,
        mapping: dict[str, Any],
        inputs_resolved: dict[str, Any],
        abstract_tool_name: str,
        concrete_tool_name: str,
        step_id: str | None,
    ) -> dict[str, Any]:
        input_code = str(mapping.get("input_mapping", "")).strip()
        if not input_code:
            return inputs_resolved
        fn = self._compile_mapping_func(input_code, "input_mapping")
        try:
            signature = inspect.signature(fn)
            params = list(signature.parameters.values())
            kwargs_compatible = True
            try:
                signature.bind_partial(**inputs_resolved)
            except TypeError:
                kwargs_compatible = False

            accepts_single_positional = (
                len(params) == 1
                and params[0].kind
                in (
                    inspect.Parameter.POSITIONAL_ONLY,
                    inspect.Parameter.POSITIONAL_OR_KEYWORD,
                )
            )
            if kwargs_compatible:
                mapped = fn(**inputs_resolved)
            elif accepts_single_positional:
                mapped = fn(inputs_resolved)
            else:
                raise TypeError("input mapping function signature is incompatible with resolved inputs")
        except Exception as exc:  # noqa: BLE001
            raise ToolMappingInputError(
                f"input mapping function failed for '{abstract_tool_name}' -> '{concrete_tool_name}': {exc}",
                abstract_tool_name=abstract_tool_name,
                concrete_tool_name=concrete_tool_name,
                step_id=step_id,
                cause=exc,
            ) from exc
        if not isinstance(mapped, dict):
            raise ToolMappingInputError(
                f"input mapping function must return an object for '{abstract_tool_name}' -> '{concrete_tool_name}'",
                abstract_tool_name=abstract_tool_name,
                concrete_tool_name=concrete_tool_name,
                step_id=step_id,
                cause=TypeError("input mapping function must return an object"),
            )
        return mapped

    def _map_tool_output(
        self,
        *,
        mapping: dict[str, Any],
        concrete_result: Any,
        abstract_tool_name: str,
        concrete_tool_name: str,
        step_id: str | None,
    ) -> Any:
        output_code = str(mapping.get("output_mapping", "")).strip()
        if not output_code:
            return concrete_result
        fn = self._compile_mapping_func(output_code, "output_mapping")
        try:
            mapped = fn(concrete_result)
        except Exception as exc:  # noqa: BLE001
            raise ToolMappingOutputError(
                f"output mapping function failed for '{abstract_tool_name}' -> '{concrete_tool_name}': {exc}",
                abstract_tool_name=abstract_tool_name,
                concrete_tool_name=concrete_tool_name,
                step_id=step_id,
                cause=exc,
            ) from exc
        return mapped

    def execute(self, plan: DSLPlan, *, initial_variables: dict[str, Any] | None = None) -> ExecutionResult:
        variables = dict(initial_variables or {})
        display_outputs: list[Any] = []
        trace: list[dict[str, Any]] = []
        persisted_artifacts: list[dict[str, Any]] = []

        def run_scoped(step_list: list[PlanStep], bindings: dict[str, Any] | None = None) -> None:
            nonlocal variables
            enclosing_variables = variables
            variables = dict(enclosing_variables)
            variables.update(bindings or {})
            try:
                run(step_list)
            finally:
                variables = enclosing_variables

        def run(step_list: list[PlanStep]) -> None:
            nonlocal variables, display_outputs, trace

            for index, step_wrapper in enumerate(step_list):
                step = step_wrapper.payload
                step_type = step_wrapper.step_type
                step_id = str(step.get("step_id", "")).strip() or None
                if step_type == "retrieve":
                    artifact_id = str(step["artifact_id"]).strip()
                    output = str(step["output"]).strip()
                    retrieved_value = self.references.get_value(artifact_id)
                    variables[output] = retrieved_value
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
                    branch = step_wrapper.true_branch if _evaluate_predicate(step["predicate"], variables) else step_wrapper.false_branch
                    trace.append(
                        {"step_index": index, "step_id": step_id, "type": step_type, "branch_size": len(branch)}
                    )
                    run_scoped(list(branch))
                    continue

                if step_type == "loop":
                    collection = _resolve_value(step["collection"], variables)
                    item_var = str(step["item_var"]).strip()
                    if not isinstance(collection, list):
                        raise DSLExecutionError("loop.collection must resolve to a list")
                    for item in collection:
                        run_scoped(list(step_wrapper.body), {item_var: item})
                    trace.append(
                        {"step_index": index, "step_id": step_id, "type": step_type, "iterations": len(collection)}
                    )
                    continue

                inputs_resolved = _resolve_value(step["inputs"], variables)
                output = str(step["output"]).strip()
                if step_type == "tool":
                    if not isinstance(inputs_resolved, dict):
                        raise DSLExecutionError("tool.inputs must resolve to an object")
                    abstract_tool_name = str(step["tool_name"]).strip()
                    concrete_tool_name, mapping = self._resolve_tool_mapping(abstract_tool_name)
                    raw_abstract_input_schema = self.abstract_tool_input_schemas.get(abstract_tool_name, {})
                    abstract_input_schema = (
                        raw_abstract_input_schema if isinstance(raw_abstract_input_schema, dict) else {}
                    )
                    self._validate_schema(
                        tool_name=abstract_tool_name,
                        step_id=step_id,
                        schema=abstract_input_schema,
                        value=inputs_resolved,
                        error_cls=AbstractToolInputSchemaError,
                        context="abstract tool input",
                    )
                    concrete_inputs = self._map_tool_inputs(
                        mapping=mapping,
                        inputs_resolved=inputs_resolved,
                        abstract_tool_name=abstract_tool_name,
                        concrete_tool_name=concrete_tool_name,
                        step_id=step_id,
                    )
                    raw_concrete_input_schema = self.concrete_tool_input_schemas.get(concrete_tool_name, {})
                    concrete_input_schema = (
                        raw_concrete_input_schema if isinstance(raw_concrete_input_schema, dict) else {}
                    )
                    self._validate_schema(
                        tool_name=concrete_tool_name,
                        step_id=step_id,
                        schema=concrete_input_schema,
                        value=concrete_inputs,
                        error_cls=ConcreteToolInputSchemaError,
                        context="concrete tool input",
                    )
                    try:
                        concrete_result = self.registry.call(concrete_tool_name, concrete_inputs)
                    except Exception as exc:  # noqa: BLE001
                        trace.append(
                            {
                                "step_index": index,
                                "step_id": step_id,
                                "type": step_type,
                                "inputs": deepcopy(step["inputs"]),
                                "tool_name": abstract_tool_name,
                                "concrete_tool_name": concrete_tool_name,
                                "concrete_args": deepcopy(concrete_inputs),
                                "output": output,
                                "result": None,
                                "error": str(exc),
                            }
                        )
                        raise ToolExecutionError(
                            f"tool '{concrete_tool_name}' failed at step '{step_id or 'unknown'}': {exc}",
                            tool_name=concrete_tool_name,
                            step_id=step_id,
                            inputs=concrete_inputs,
                            cause=exc,
                            trace_snapshot=list(trace),
                        ) from exc
                    raw_concrete_schema = self.concrete_tool_output_schemas.get(concrete_tool_name, {})
                    concrete_schema = raw_concrete_schema if isinstance(raw_concrete_schema, dict) else {}
                    self._validate_schema(
                        tool_name=concrete_tool_name,
                        step_id=step_id,
                        schema=concrete_schema,
                        value=concrete_result,
                        error_cls=ConcreteToolOutputSchemaError,
                        context="concrete tool output",
                    )
                    abstract_result = self._map_tool_output(
                        mapping=mapping,
                        concrete_result=concrete_result,
                        abstract_tool_name=abstract_tool_name,
                        concrete_tool_name=concrete_tool_name,
                        step_id=step_id,
                    )
                    raw_abstract_schema = self.abstract_tool_output_schemas.get(abstract_tool_name, {})
                    abstract_schema = (
                        raw_abstract_schema
                        if isinstance(raw_abstract_schema, dict) and raw_abstract_schema
                        else concrete_schema
                    )
                    self._validate_schema(
                        tool_name=abstract_tool_name,
                        step_id=step_id,
                        schema=raw_abstract_schema if isinstance(raw_abstract_schema, dict) else {},
                        value=abstract_result,
                        error_cls=AbstractToolOutputSchemaError,
                        context="abstract tool output",
                    )
                    variables[output] = abstract_result
                    artifact_id = f"{output}:{step_id or 'unknown'}"
                    persisted_artifacts.append(
                        {
                            "output_var": output,
                            "artifact_id": artifact_id,
                            "value": deepcopy(abstract_result),
                            "metadata": {
                                "source": "tool_output",
                                "step_id": step_id or "",
                                "output_var": output,
                                "intent": str(step.get("intent", "")).strip(),
                                "output_semantics": str(step.get("output_semantics", "")).strip(),
                                "schema": abstract_schema if isinstance(abstract_schema, dict) else concrete_schema,
                                "concrete_schema": concrete_schema,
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
                            "tool_name": abstract_tool_name,
                            "concrete_tool_name": concrete_tool_name,
                            "concrete_args": deepcopy(concrete_inputs),
                            "output": output,
                            "result": deepcopy(abstract_result),
                        }
                    )
                    continue

                if not isinstance(inputs_resolved, list):
                    inputs_resolved = [inputs_resolved]
                output_schema = step["output_schema"]
                prompt = str(step["prompt"]).strip()
                schema_dict = output_schema if isinstance(output_schema, dict) else {}
                try:
                    q_result = self.qllm.run(
                        prompt=prompt, inputs=inputs_resolved, output_schema=output_schema
                    )
                except Exception as exc:  # noqa: BLE001
                    trace.append(
                        {
                            "step_index": index,
                            "step_id": step_id,
                            "type": step_type,
                            "inputs": deepcopy(step["inputs"]),
                            "output": output,
                            "prompt": prompt,
                            "result": None,
                            "error": str(exc),
                            "output_schema": deepcopy(schema_dict),
                        }
                    )
                    if isinstance(exc, QLLMExecutionError):
                        merged_schema = (
                            exc.output_schema if exc.output_schema is not None else schema_dict
                        )
                        raise QLLMExecutionError(
                            str(exc),
                            step_id=step_id,
                            cause=exc.cause,
                            output_schema=merged_schema,
                            trace_snapshot=list(trace),
                        ) from exc
                    raise QLLMExecutionError(
                        f"q-llm failed at step '{step_id or 'unknown'}': {exc}",
                        step_id=step_id,
                        cause=exc,
                        output_schema=schema_dict,
                        trace_snapshot=list(trace),
                    ) from exc
                variables[output] = q_result
                artifact_id = f"{output}:{step_id or 'unknown'}"
                schema = output_schema if isinstance(output_schema, dict) else {}
                persisted_artifacts.append(
                    {
                        "output_var": output,
                        "artifact_id": artifact_id,
                        "value": deepcopy(q_result),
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
                trace.append(
                    {
                        "step_index": index,
                        "step_id": step_id,
                        "type": step_type,
                        "inputs": deepcopy(step["inputs"]),
                        "output": output,
                        "prompt": prompt,
                        "result": deepcopy(q_result),
                    }
                )

        run(plan.steps)
        return ExecutionResult(
            variables=variables,
            display_outputs=display_outputs,
            trace=trace,
            persisted_artifacts=persisted_artifacts,
        )
