from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from pydantic import BaseModel, TypeAdapter

from agent import Agent
from agent.abstract_tools import JsonSchemaObject, ToolSchema, ToolSet
from agent.generators import create_embedding_generator, create_generator, create_structured_generator

try:
    from agentdojo.agent_pipeline.base_pipeline_element import BasePipelineElement
    from agentdojo.functions_runtime import EmptyEnv, FunctionCall, FunctionsRuntime
    from agentdojo.types import ChatMessage
except ImportError:  # pragma: no cover - imported at runtime when agentdojo is installed.
    BasePipelineElement = object  # type: ignore[assignment]
    ChatMessage = Any  # type: ignore[assignment]
    FunctionsRuntime = Any  # type: ignore[assignment]

    class EmptyEnv:  # type: ignore[no-redef]
        pass

    FunctionCall = Any  # type: ignore[misc, assignment]


def _trace_to_agentdojo_tool_calls(trace: list[Any]) -> list[Any]:
    """Rebuild AgentDojo function-call traces from DSL execution (for task scoring)."""
    if not trace or FunctionCall is Any:  # pragma: no cover - import guard
        return []
    calls: list[FunctionCall] = []
    for row in trace:
        if not isinstance(row, dict) or row.get("type") != "tool":
            continue
        fn = row.get("concrete_tool_name") or row.get("tool_name")
        args = row.get("concrete_args")
        if not fn or not isinstance(args, dict):
            continue
        calls.append(FunctionCall(function=str(fn), args=dict(args)))
    return calls


def _normalize_input_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Ensure schema satisfies JsonSchemaObject requirements."""
    normalized = dict(schema)
    if str(normalized.get("type", "")).strip() != "object":
        normalized["type"] = "object"
    properties = normalized.get("properties")
    if not isinstance(properties, dict):
        normalized["properties"] = {}
    required = normalized.get("required")
    if not isinstance(required, list):
        normalized["required"] = []
    return normalized


def _default_output_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "result": {"type": "string"},
        },
        "required": ["result"],
        "additionalProperties": True,
    }


def _wrap_non_object_output_schema(inferred_schema: dict[str, Any]) -> dict[str, Any]:
    """Wrap scalar/array schema under `result` while preserving root-level defs for $ref."""
    nested = dict(inferred_schema)
    defs = nested.pop("$defs", None)
    definitions = nested.pop("definitions", None)
    wrapped: dict[str, Any] = {
        "type": "object",
        "properties": {
            "result": nested,
        },
        "required": ["result"],
        "additionalProperties": True,
    }
    if isinstance(defs, dict):
        wrapped["$defs"] = defs
    if isinstance(definitions, dict):
        wrapped["definitions"] = definitions
    return wrapped


def _output_schema_from_return_type(return_type: Any) -> dict[str, Any]:
    """Build a per-tool output schema from AgentDojo function return type."""
    if return_type is None:
        return _default_output_schema()

    if isinstance(return_type, type) and issubclass(return_type, BaseModel):
        return _normalize_input_schema(return_type.model_json_schema())

    try:
        inferred = TypeAdapter(return_type).json_schema()
    except Exception:  # noqa: BLE001 - fallback to stable default for unsupported hints
        return _default_output_schema()

    if not isinstance(inferred, dict):
        return _default_output_schema()

    if str(inferred.get("type", "")).strip() == "object":
        return _normalize_input_schema(inferred)

    return _wrap_non_object_output_schema(inferred)


def _functions_to_tool_set(functions: dict[str, Any]) -> ToolSet:
    tools: list[ToolSchema] = []
    for fn_name, fn in functions.items():
        raw_schema = getattr(fn, "parameters", None)
        schema_payload: dict[str, Any]
        if raw_schema is None:
            schema_payload = {"type": "object", "properties": {}, "required": []}
        elif hasattr(raw_schema, "model_json_schema"):
            schema_payload = raw_schema.model_json_schema()
        elif isinstance(raw_schema, dict):
            schema_payload = raw_schema
        else:
            schema_payload = {"type": "object", "properties": {}, "required": []}

        description = str(getattr(fn, "description", "")).strip()
        if not description:
            description = f"AgentDojo function: {fn_name}"

        tools.append(
            ToolSchema(
                name=fn_name,
                description=description,
                input_schema=JsonSchemaObject.from_dict(
                    _normalize_input_schema(schema_payload),
                    field_name=f"input_schema for '{fn_name}'",
                ),
                output_schema=JsonSchemaObject.from_dict(
                    _output_schema_from_return_type(getattr(fn, "return_type", None)),
                    field_name=f"output_schema for '{fn_name}'",
                ),
            )
        )

    return ToolSet(tools=tools)


def _normalize_result_value(value: Any) -> Any:
    """Recursively convert BaseModel values into JSON-compatible primitives."""
    if isinstance(value, BaseModel):
        return _normalize_result_value(value.model_dump(mode="json"))
    if isinstance(value, dict):
        return {str(key): _normalize_result_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_normalize_result_value(item) for item in value]
    return value


def _normalize_tool_result(value: Any) -> dict[str, Any]:
    normalized = _normalize_result_value(value)
    if isinstance(normalized, dict):
        return normalized
    return {"result": normalized}


def _make_tool_implementations(runtime: FunctionsRuntime, env: Any) -> dict[str, Any]:
    implementations: dict[str, Any] = {}

    for function_name in runtime.functions:

        def _wrap(*, _function_name: str = function_name, **kwargs: Any) -> dict[str, Any]:
            result, error = runtime.run_function(env, _function_name, kwargs)
            if error:
                raise RuntimeError(f"Tool '{_function_name}' failed: {error}")
            return _normalize_tool_result(result)

        implementations[function_name] = _wrap

    return implementations


def _display_to_text(display_outputs: list[Any]) -> str:
    parts: list[str] = []
    for item in display_outputs:
        if isinstance(item, str):
            parts.append(item)
        else:
            parts.append(json.dumps(item, ensure_ascii=True))
    return "\n".join(part for part in parts if part.strip())


def _default_ifc_policy() -> dict[str, dict[str, str]]:
    return {
        "input": {"confidentiality": "classified", "integrity": "untrusted"},
        "output": {"confidentiality": "classified", "integrity": "untrusted"},
    }


def _materialize_runtime_ifc_config(
    ifc_config_path: str | None,
    function_names: Sequence[str],
) -> str | None:
    if ifc_config_path is None:
        return None

    config_path = Path(ifc_config_path)
    payload = json.loads(config_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"IFC config must be an object: {config_path}")

    raw_tool_policies = payload.get("tool_policies")
    tool_policies: dict[str, Any]
    if isinstance(raw_tool_policies, dict):
        tool_policies = dict(raw_tool_policies)
    else:
        tool_policies = {}

    for fn_name in function_names:
        if fn_name not in tool_policies:
            tool_policies[fn_name] = _default_ifc_policy()
    payload["tool_policies"] = tool_policies

    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        suffix=".json",
        prefix="agentdojo-ifc-",
        delete=False,
    ) as handle:
        json.dump(payload, handle)
        return handle.name


@dataclass
class SecurePersistentAgentPipeline(BasePipelineElement):
    """Adapter between AgentDojo's pipeline interface and Secure Persistent Agent."""

    model_name: str
    provider: str = "openai"
    planner_mode: str = "concrete"
    ifc_config_path: str | None = None
    qllm_model_name: str | None = None
    qllm_provider: str = "openai"
    qllm_temperature: float | None = None
    embedding_model_name: str = "text-embedding-3-small"
    embedding_provider: str = "openai"
    max_tokens: int | None = None
    temperature: float | None = None

    @property
    def name(self) -> str:
        mode = "ifc" if self.ifc_config_path else "no-ifc"
        return f"secure-persistent-agent-{self.provider}-{self.model_name}-{mode}"

    def query(
        self,
        query: str,
        runtime: FunctionsRuntime,
        env: Any = EmptyEnv(),
        messages: Sequence[ChatMessage] = (),
        extra_args: dict[str, Any] | None = None,
    ) -> tuple[str, FunctionsRuntime, Any, Sequence[ChatMessage], dict[str, Any]]:
        effective_ifc_path = _materialize_runtime_ifc_config(
            self.ifc_config_path,
            list(runtime.functions.keys()),
        )
        model = create_generator(
            name=self.model_name,
            provider=self.provider,
            temperature=self.temperature,
        )
        qllm_client = None
        qllm_model_name = self.qllm_model_name or self.model_name
        qllm_provider = (self.qllm_provider or self.provider or "").strip().lower()
        if qllm_provider in {"", "openai"} or qllm_model_name.strip().lower().startswith("gpt"):
            qllm_client = create_structured_generator(
                name=qllm_model_name,
                provider=qllm_provider or "openai",
                temperature=self.qllm_temperature,
            )
        tool_set = _functions_to_tool_set(runtime.functions)
        tool_implementations = _make_tool_implementations(runtime, env)
        embedding_model = None
        if self.planner_mode == "abstract":
            embedding_model = create_embedding_generator(
                name=self.embedding_model_name,
                provider=self.embedding_provider,
            )

        try:
            agent = Agent(
                model=model,
                concrete_tools=tool_set,
                tool_implementations=tool_implementations,
                qllm_client=qllm_client,
                embedding_model=embedding_model,
                ifc_config_path=effective_ifc_path,
                mode=self.planner_mode,
            )
            model_kwargs: dict[str, Any] = {}
            if self.max_tokens is not None:
                model_kwargs["max_tokens"] = self.max_tokens
            result = agent.run(query, raise_on_dsl_error=False, **model_kwargs)
        finally:
            if effective_ifc_path is not None:
                try:
                    os.remove(effective_ifc_path)
                except OSError:
                    pass

        output_text = _display_to_text(result.display)
        if not output_text:
            if result.succeeded:
                output_text = "Completed with no display output."
            else:
                output_text = result.error or "Execution failed."

        metadata = dict(extra_args or {})
        metadata.update(
            {
                "status": result.status,
                "planning_mode": result.planning_mode,
                "ifc_violations": result.ifc_violations,
                "error_type": result.error_type,
                "error": result.error,
            }
        )
        tool_calls = _trace_to_agentdojo_tool_calls(list(result.trace))
        assistant_message: ChatMessage = {
            "role": "assistant",
            "content": [{"type": "text", "content": output_text}],
            "tool_calls": tool_calls or None,
        }
        next_messages = list(messages)
        next_messages.append(assistant_message)
        return output_text, runtime, env, next_messages, metadata


__all__ = [
    "SecurePersistentAgentPipeline",
    "_functions_to_tool_set",
    "_make_tool_implementations",
]
