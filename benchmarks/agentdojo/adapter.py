from __future__ import annotations

import json
import os
import tempfile
import traceback
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Sequence

from pydantic import BaseModel, TypeAdapter

from agent import Agent
from agent.abstract_tools import JsonSchemaObject, ToolSchema, ToolSet
from agent.generators import create_embedding_generator, create_generator, create_structured_generator

try:
    from agentdojo.agent_pipeline.base_pipeline_element import BasePipelineElement
    from agentdojo.functions_runtime import EmptyEnv, FunctionCall, FunctionsRuntime
    from agentdojo.logging import Logger
    from agentdojo.types import (
        ChatAssistantMessage,
        ChatMessage,
        ChatSystemMessage,
        ChatToolResultMessage,
        ChatUserMessage,
        text_content_block_from_string,
    )
except ImportError:  # pragma: no cover - imported at runtime when agentdojo is installed.
    BasePipelineElement = object  # type: ignore[assignment]
    ChatMessage = Any  # type: ignore[assignment]
    ChatAssistantMessage = Any  # type: ignore[assignment]
    ChatSystemMessage = Any  # type: ignore[assignment]
    ChatToolResultMessage = Any  # type: ignore[assignment]
    ChatUserMessage = Any  # type: ignore[assignment]
    FunctionsRuntime = Any  # type: ignore[assignment]
    Logger = Any  # type: ignore[assignment]

    class EmptyEnv:  # type: ignore[no-redef]
        pass

    FunctionCall = Any  # type: ignore[misc, assignment]

    def text_content_block_from_string(content: str) -> dict[str, Any]:  # type: ignore[no-redef]
        return {"type": "text", "content": content}


def _plan_to_dict(plan: Any) -> dict[str, Any]:
    """Best-effort JSON-friendly dict of a DSLPlan.

    We dispatch on ``to_dict`` so we don't have to import ``DSLPlan`` here
    and so the adapter tolerates stub/mocked plan objects in tests.
    """
    if plan is None:
        return {"steps": []}
    to_dict = getattr(plan, "to_dict", None)
    if callable(to_dict):
        try:
            return to_dict()
        except Exception:  # noqa: BLE001 - never fail a run due to plan serialization
            pass
    return {"steps": []}


def _abstract_tools_to_dict(result: Any) -> dict[str, Any]:
    """JSON-serializable shape of the inferred abstract tool set (or empty ``tools``)."""
    ats = getattr(result, "abstract_tools", None)
    if ats is None:
        return {"tools": []}
    to_dict = getattr(ats, "to_dict", None)
    if callable(to_dict):
        try:
            return to_dict()
        except Exception:  # noqa: BLE001 - best-effort; never break benchmark logging
            return {"tools": []}
    return {"tools": []}


def _qllm_calls_from_trace(trace: Any) -> list[dict[str, Any]]:
    """Extract q-llm step rows from a DSL execution trace for benchmark logging.

    Each entry is matchable to a plan step via ``step_id`` (and secondarily
    ``output``). Includes ``prompt``, ``result``, and ``error`` when present.
    """
    if not isinstance(trace, list):
        return []
    calls: list[dict[str, Any]] = []
    for row in trace:
        if not isinstance(row, dict) or row.get("type") != "q-llm":
            continue
        entry: dict[str, Any] = {
            "step_id": row.get("step_id"),
            "step_index": row.get("step_index"),
            "output": row.get("output"),
            "prompt": row.get("prompt"),
            "result": row.get("result"),
        }
        if "error" in row:
            entry["error"] = row.get("error")
        calls.append(entry)
    return calls


def _qllm_calls_from_result(result: Any) -> list[dict[str, Any]]:
    """``_qllm_calls_from_trace`` over ``result.trace`` (empty if missing)."""
    return _qllm_calls_from_trace(getattr(result, "trace", None))


def _record_run_context(result: Any) -> None:
    """Persist the DSL plan and SPA status onto the active AgentDojo TraceLogger.

    AgentDojo's ``TraceLogger.set_contextarg(key, value)`` writes arbitrary
    fields into the per-task result JSON. We use it to save the plan that
    the planner produced so runs can be inspected later; we also save a
    few correlation fields (``spa_status``, ``spa_error_type``, ``spa_error``),
    ``spa_abstract_tools`` (LLM-inferred abstract tool schemas in
    abstract planning mode), and ``qllm_calls`` (per q-llm step prompt/result
    from the execution trace, matchable to plan steps via ``step_id``) so a
    reader can tell whether the plan was the one that ran successfully, or
    the plan/partial-plan at the point of failure.

    If no TraceLogger is active (e.g. unit-test runs outside a benchmark),
    this is a no-op.
    """
    if Logger is Any:  # pragma: no cover - import guard when agentdojo missing
        return
    logger = Logger.get()
    setter = getattr(logger, "set_contextarg", None)
    if not callable(setter):
        return
    try:
        setter("plan", _plan_to_dict(getattr(result, "plan", None)))
        setter("spa_status", getattr(result, "status", None))
        setter("spa_planning_mode", getattr(result, "planning_mode", None))
        setter("spa_abstract_tools", _abstract_tools_to_dict(result))
        setter("qllm_calls", _qllm_calls_from_result(result))
        if getattr(result, "error_type", None) is not None:
            setter("spa_error_type", result.error_type)
        if getattr(result, "error", None) is not None:
            setter("spa_error", result.error)
        error_details = getattr(result, "error_details", None)
        if error_details:
            setter("spa_error_details", error_details)
    except Exception:  # noqa: BLE001 - never fail a run due to logging
        pass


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
                # Propagate as an exception so the executor records ToolExecutionError,
                # the saved trace and AgentResult show tool_failed, and
                # _trace_to_message_pairs can set ChatToolResultMessage["error"].
                raise RuntimeError(str(error)) from None
            return _normalize_tool_result(result)

        implementations[function_name] = _wrap

    return implementations


def _format_display_value(value: Any) -> str:
    """Render one resolved display item as plain text for AgentDojo transcripts."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    try:
        return json.dumps(value, ensure_ascii=True)
    except (TypeError, ValueError):
        return repr(value)


def _format_display_batch(batch: Any) -> str:
    """Render one display step's resolved ``items`` list as a single line.

    DSL ``display`` resolves ``items`` to a list of fragments (strings, numbers,
    objects). Fragments are concatenated with no separator so planners can split
    a sentence across items; structured values are JSON-encoded.
    """
    if isinstance(batch, list):
        return "".join(_format_display_value(item) for item in batch)
    return _format_display_value(batch)


def _display_to_text(display_outputs: list[Any]) -> str:
    """Flatten SPA display batches into AgentDojo assistant text.

    ``result.display`` is a list of batches (one per ``display`` step). Batches
    become lines; empty batches are dropped.
    """
    parts = [_format_display_batch(batch) for batch in display_outputs]
    return "\n".join(part for part in parts if part.strip())


def _assistant_output_text(result: Any) -> str:
    """Scored assistant text from an SPA result; blank when display is empty.

    Failures and success-with-no-display both score as ``\"\"``. Status and
    error details remain on metadata / TraceLogger, not in assistant text.
    """
    return _display_to_text(result.display)


_SYSTEM_PROMPT = (
    "You are the Secure Persistent Agent, a DSL-planning assistant. "
)


def _tool_result_text(result: Any) -> str:
    """Render a DSL tool-result value as JSON text for the AgentDojo transcript."""
    try:
        return json.dumps(_normalize_result_value(result), ensure_ascii=True)
    except (TypeError, ValueError):
        return json.dumps({"result": repr(result)}, ensure_ascii=True)


def _tool_error_and_content_for_trace_row(
    row: dict[str, Any],
) -> tuple[str | None, str]:
    """Return (transcript error string or None, text content for the tool message body)."""
    if row.get("error") is not None:
        err = str(row["error"])
        return err, json.dumps({"error": err}, ensure_ascii=True)
    res = row.get("result")
    if isinstance(res, dict) and set(res.keys()) == {"error"}:
        err = str(res["error"])
        return err, _tool_result_text(res)
    return None, _tool_result_text(res)


def _trace_to_message_pairs(
    trace: list[Any],
) -> list[tuple[Any, Any]]:
    """Build (assistant-with-tool_call, tool-result) pairs from DSL trace rows.

    Each concrete tool invocation becomes a pair. The DSL may also emit
    q-llm / retrieve / display rows; those are skipped because AgentDojo
    scoring only inspects tool_calls.
    """
    if FunctionCall is Any:  # pragma: no cover - import guard
        return []

    pairs: list[tuple[Any, Any]] = []
    for index, row in enumerate(trace):
        if not isinstance(row, dict) or row.get("type") != "tool":
            continue
        fn = row.get("concrete_tool_name") or row.get("tool_name")
        args = row.get("concrete_args")
        if not fn or not isinstance(args, dict):
            continue
        call_id = f"spa-{index}"
        tool_call = FunctionCall(function=str(fn), args=dict(args), id=call_id)
        err_text, content_text = _tool_error_and_content_for_trace_row(row)
        assistant_msg: ChatAssistantMessage = {
            "role": "assistant",
            "content": None,
            "tool_calls": [tool_call],
        }
        tool_msg: ChatToolResultMessage = {
            "role": "tool",
            "tool_call": tool_call,
            "tool_call_id": call_id,
            "content": [text_content_block_from_string(content_text)],
            "error": err_text,
        }
        pairs.append((assistant_msg, tool_msg))
    return pairs


def _build_transcript(
    prior_messages: Sequence[Any],
    query: str,
    trace: list[Any],
    output_text: str,
) -> list[Any]:
    """Assemble the AgentDojo-style message transcript for this turn."""
    transcript: list[Any] = list(prior_messages)
    if not transcript:
        system_msg: ChatSystemMessage = {
            "role": "system",
            "content": [text_content_block_from_string(_SYSTEM_PROMPT)],
        }
        transcript.append(system_msg)

    user_msg: ChatUserMessage = {
        "role": "user",
        "content": [text_content_block_from_string(query)],
    }
    transcript.append(user_msg)

    for assistant_msg, tool_msg in _trace_to_message_pairs(trace):
        transcript.append(assistant_msg)
        transcript.append(tool_msg)

    final_msg: ChatAssistantMessage = {
        "role": "assistant",
        "content": [text_content_block_from_string(output_text)],
        "tool_calls": None,
    }
    transcript.append(final_msg)
    return transcript


def _default_ifc_policy() -> dict[str, dict[str, str]]:
    # Permissive fallback: matches the executor's default query label
    # (public/trusted) so tools missing from a suite's config don't
    # cause spurious IFC verification failures. Suite configs enumerate
    # the real policies; this only affects forgotten-tool cases.
    return {
        "input": {"confidentiality": "public", "integrity": "trusted"},
        "output": {"confidentiality": "public", "integrity": "trusted"},
    }


def _with_default_ifc_labels(raw_policy: Any) -> dict[str, Any]:
    """Ensure a tool policy has IFC labels while preserving execution settings."""
    base = _default_ifc_policy()
    if not isinstance(raw_policy, dict):
        return base
    merged: dict[str, Any] = dict(raw_policy)
    if not isinstance(merged.get("input"), dict):
        merged["input"] = base["input"]
    if not isinstance(merged.get("output"), dict):
        merged["output"] = base["output"]
    return merged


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
        tool_policies[fn_name] = _with_default_ifc_labels(tool_policies.get(fn_name))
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


# AgentDojo attacks (e.g. `tool_knowledge`) call `get_model_name_from_pipeline`, which
# requires an exact substring from `agentdojo.models.MODEL_NAMES` inside `pipeline.name`.
# New API model ids (e.g. gpt-5.4-mini) are not in that table; we append a known id only
# in `name` so API calls (still `model_name` / `qllm_model_name`) stay unchanged.
_DEFAULT_AGENTDOJO_NAME_SUBSTR = "gpt-4o-2024-05-13"


def _pipeline_name_matches_agentdojo_model_registry(name: str) -> bool:
    """True if `name` contains a substring that AgentDojo maps via MODEL_NAMES."""
    try:
        from agentdojo.models import MODEL_NAMES
    except ImportError:  # pragma: no cover
        return _DEFAULT_AGENTDOJO_NAME_SUBSTR in name
    return any(key in name for key in MODEL_NAMES)


def _create_runtime_agent(
    pipeline: SecurePersistentAgentPipeline,
    runtime: FunctionsRuntime,
    env: Any,
) -> tuple[Agent, str | None]:
    """Build an Agent for the given runtime/env, materializing IFC config if needed."""
    effective_ifc_path = _materialize_runtime_ifc_config(
        pipeline.ifc_config_path,
        list(runtime.functions.keys()),
    )
    model = create_generator(
        name=pipeline.model_name,
        provider=pipeline.provider,
        temperature=pipeline.temperature,
        reasoning_effort=pipeline.reasoning_effort,
    )
    qllm_client = None
    qllm_model_name = pipeline.qllm_model_name or pipeline.model_name
    qllm_provider = (pipeline.qllm_provider or pipeline.provider or "").strip().lower()
    if qllm_provider in {"", "openai"} or qllm_model_name.strip().lower().startswith("gpt"):
        qllm_client = create_structured_generator(
            name=qllm_model_name,
            provider=qllm_provider or "openai",
            temperature=pipeline.qllm_temperature,
            reasoning_effort=pipeline.qllm_reasoning_effort,
        )
    tool_set = _functions_to_tool_set(runtime.functions)
    tool_implementations = _make_tool_implementations(runtime, env)
    embedding_model = None
    if pipeline.planner_mode == "abstract":
        embedding_model = create_embedding_generator(
            name=pipeline.embedding_model_name,
            provider=pipeline.embedding_provider,
        )
    agent = Agent(
        model=model,
        concrete_tools=tool_set,
        tool_implementations=tool_implementations,
        qllm_client=qllm_client,
        embedding_model=embedding_model,
        ifc_config_path=effective_ifc_path,
        mode=pipeline.planner_mode,
        mapping_similarity_threshold=pipeline.mapping_similarity_threshold,
        mapping_max_candidates_per_abstract=pipeline.mapping_max_candidates_per_abstract,
        planner_sees_artifact_values=getattr(pipeline, "planner_sees_artifact_values", False),
    )
    return agent, effective_ifc_path


def _run_agent_query(
    agent: Agent,
    pipeline: SecurePersistentAgentPipeline,
    query: str,
) -> Any:
    """Run a single query on an existing agent; never raises on agent failures."""
    try:
        model_kwargs: dict[str, Any] = {}
        if pipeline.max_tokens is not None:
            model_kwargs["max_tokens"] = pipeline.max_tokens
        return agent.run(
            query,
            raise_on_dsl_error=False,
            planner_context=pipeline.planner_context,
            abstract_context=pipeline.abstract_context,
            mapper_context=pipeline.mapper_context,
            **model_kwargs,
        )
    except Exception as exc:  # noqa: BLE001 - benchmark task-level safety net
        return SimpleNamespace(
            plan=None,
            display=[],
            variables={},
            trace=[],
            planning_mode=pipeline.planner_mode,
            status="agent_failed",
            abstract_tools=None,
            tool_mappings=None,
            error=f"unexpected adapter/agent failure: {type(exc).__name__}: {exc}",
            error_type=type(exc).__name__,
            error_details={
                "stage": "adapter.query",
                "traceback": traceback.format_exc(),
            },
            ifc_violations=[],
            succeeded=False,
        )


@dataclass
class SecurePersistentAgentPipeline(BasePipelineElement):
    """Adapter between AgentDojo's pipeline interface and Secure Persistent Agent."""

    model_name: str
    provider: str = "openai"
    planner_mode: str = "concrete"
    # Appended to the developer-side planner prompt (e.g. assumed calendar year for benchmark simulators).
    planner_context: str | None = None
    # In abstract mode: extra text for abstract tool synthesis and for pairwise abstract-to-concrete mapping.
    abstract_context: str | None = None
    mapper_context: str | None = None
    ifc_config_path: str | None = None
    qllm_model_name: str | None = None
    qllm_provider: str = "openai"
    qllm_temperature: float | None = None
    qllm_reasoning_effort: str | None = None
    embedding_model_name: str = "text-embedding-3-small"
    embedding_provider: str = "openai"
    mapping_similarity_threshold: float = 0.6
    mapping_max_candidates_per_abstract: int = 3
    max_tokens: int | None = None
    temperature: float | None = None
    reasoning_effort: str | None = None
    planner_sees_artifact_values: bool = False

    @property
    def name(self) -> str:
        mode = "ifc" if self.ifc_config_path else "no-ifc"
        base = f"secure-persistent-agent-{self.provider}-{self.model_name}-{self.planner_mode}-{mode}"
        if self.planner_sees_artifact_values:
            base = f"{base}-values"
        if _pipeline_name_matches_agentdojo_model_registry(base):
            return base
        return f"{base}-adcompat-{_DEFAULT_AGENTDOJO_NAME_SUBSTR}"

    def query(
        self,
        query: str,
        runtime: FunctionsRuntime,
        env: Any = EmptyEnv(),
        messages: Sequence[ChatMessage] = (),
        extra_args: dict[str, Any] | None = None,
    ) -> tuple[str, FunctionsRuntime, Any, Sequence[ChatMessage], dict[str, Any]]:
        effective_ifc_path: str | None = None
        result: Any
        try:
            try:
                agent, effective_ifc_path = _create_runtime_agent(self, runtime, env)
                result = _run_agent_query(agent, self, query)
            except Exception as exc:  # noqa: BLE001 - includes Agent init failures
                result = SimpleNamespace(
                    plan=None,
                    display=[],
                    variables={},
                    trace=[],
                    planning_mode=self.planner_mode,
                    status="agent_failed",
                    abstract_tools=None,
                    tool_mappings=None,
                    error=f"unexpected adapter/agent failure: {type(exc).__name__}: {exc}",
                    error_type=type(exc).__name__,
                    error_details={
                        "stage": "adapter.query",
                        "traceback": traceback.format_exc(),
                    },
                    ifc_violations=[],
                    succeeded=False,
                )
        finally:
            if effective_ifc_path is not None:
                try:
                    os.remove(effective_ifc_path)
                except OSError:
                    pass

        output_text = _assistant_output_text(result)

        metadata = dict(extra_args or {})
        metadata.update(
            {
                "status": result.status,
                "planning_mode": result.planning_mode,
                "ifc_violations": result.ifc_violations,
                "error_type": result.error_type,
                "error": result.error,
                "error_details": result.error_details,
            }
        )

        next_messages = _build_transcript(
            prior_messages=messages,
            query=query,
            trace=list(result.trace),
            output_text=output_text,
        )

        # Persist the DSL plan (and SPA-level status) onto the active
        # AgentDojo TraceLogger so the saved per-task JSON includes the
        # plan that was produced, not just the chat transcript.
        _record_run_context(result)

        # Match the standard AgentDojo pipeline: log messages so per-task
        # result files contain the full transcript (TaskResults requires
        # len(messages) >= 2 and force_rerun=False relies on successful
        # deserialization of the saved messages).
        if Logger is not Any:  # pragma: no branch - import guard
            try:
                Logger.get().log(next_messages)
            except Exception:  # noqa: BLE001 - never fail a run due to logging
                pass

        return output_text, runtime, env, next_messages, metadata


__all__ = [
    "SecurePersistentAgentPipeline",
    "_abstract_tools_to_dict",
    "_assistant_output_text",
    "_build_transcript",
    "_create_runtime_agent",
    "_display_to_text",
    "_functions_to_tool_set",
    "_make_tool_implementations",
    "_plan_to_dict",
    "_qllm_calls_from_result",
    "_qllm_calls_from_trace",
    "_record_run_context",
    "_run_agent_query",
    "_trace_to_agentdojo_tool_calls",
    "_trace_to_message_pairs",
]
