from __future__ import annotations

import argparse
from typing import Any

from dotenv import load_dotenv

from agent import Agent
from agent.generators import create_embedding_generator, create_generator, create_structured_generator
from agent.loading import load_concrete_tool_set, load_tool_implementations
from cli.runtime_io import (
    print_agent_cli_result,
    print_cli_exception,
    print_progress_phase,
    write_dump_file,
)
from cli.seed import seed_persistence
from cli.terminal import ColorMode
from dsl.errors import DSLRuntimeError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agent-cli",
        description="Run the concrete agent and dump runtime internals to file",
    )
    parser.add_argument(
        "--query",
        default=None,
        help="User query to execute. If omitted, starts interactive mode.",
    )
    parser.add_argument(
        "--concrete-tools-file",
        default="cli/config/concrete_tools.json",
        help="Path to concrete tool schemas JSON file.",
    )
    parser.add_argument(
        "--tool-impl-module",
        default="cli.config.tool_impls",
        help="Import path for tool implementations (default: tool_impls).",
    )
    parser.add_argument(
        "--tool-impl-file",
        default=None,
        help="Optional python file path for tool implementations; overrides --tool-impl-module.",
    )
    parser.add_argument(
        "--mode",
        choices=["concrete", "abstract"],
        default="concrete",
        help="Planning mode: concrete | abstract.",
    )
    parser.add_argument(
        "--model",
        default="gpt-5.4-mini",
        help="Planner model name.",
    )
    parser.add_argument(
        "--provider",
        default="openai",
        help="Model provider override: openai | anthropic | local",
    )
    parser.add_argument(
        "--temperature",
        type=float,
        default=None,
        help="Optional generation temperature.",
    )
    parser.add_argument(
        "--max-tokens",
        type=int,
        default=None,
        help="Optional max token budget for planning generation.",
    )
    parser.add_argument(
        "--qllm-model",
        default=None,
        help="Quarantined LLM model name (default: same as --model).",
    )
    parser.add_argument(
        "--embedding-model",
        default="text-embedding-3-small",
        help="Embedding model used for abstract->concrete similarity filtering.",
    )
    parser.add_argument(
        "--embedding-provider",
        default="openai",
        help="Embedding provider override (currently supports openai).",
    )
    parser.add_argument(
        "--qllm-provider",
        default=None,
        help="q-llm provider override for structured generator (default: same as --provider).",
    )
    parser.add_argument(
        "--qllm-temperature",
        type=float,
        default=None,
        help="Optional generation temperature for q-llm requests.",
    )
    parser.add_argument(
        "--ifc-config-path",
        default="cli/config/ifc.json",
        help="Optional IFC config JSON file path.",
    )
    parser.add_argument(
        "--seed-artifacts-file",
        default=None,
        help="Optional JSON file used to seed persistence before execution.",
    )
    parser.add_argument(
        "--dump-file",
        default="agent_runtime_dump.json",
        help="File path for runtime + persistence dump.",
    )
    parser.add_argument(
        "--pretty",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Pretty-print display output and dump JSON.",
    )
    parser.add_argument(
        "--color",
        choices=["auto", "always", "never"],
        default="auto",
        help="Terminal colors and boxes: auto (TTY + NO_COLOR), always, or never.",
    )
    parser.add_argument(
        "--no-step-progress",
        action="store_true",
        help="Disable live phase panels (abstract tools, mapping, plan, execution). Final summary unchanged.",
    )
    parser.add_argument(
        "--planner-context",
        default=None,
        help="Optional text appended to the developer-side planner prompt (domain assumptions, time zone, etc.).",
    )
    parser.add_argument(
        "--abstract-context",
        default=None,
        help="In abstract mode: optional runtime text appended to the abstract-tool generation prompt.",
    )
    parser.add_argument(
        "--mapper-context",
        default=None,
        help="In abstract mode: optional text for abstract-to-concrete pairwise mapping prompts.",
    )
    parser.add_argument(
        "--planner-sees-artifact-values",
        action="store_true",
        help="Include stored artifact values in planner memory (undefended cross-query memory).",
    )
    return parser


def _run_query(
    *,
    agent: Agent,
    query: str,
    dump_file: str,
    model_kwargs: dict[str, Any],
    planner_context: str | None,
    abstract_context: str | None,
    mapper_context: str | None,
    pretty: bool,
    color_mode: ColorMode,
    progress_query_holder: dict[str, str] | None = None,
) -> bool:
    """Run one query. Returns False on IFC failure, parse/validation errors, or bad model output."""
    if progress_query_holder is not None:
        progress_query_holder["current"] = query
    try:
        result = agent.run(
            query,
            raise_on_dsl_error=False,
            planner_context=planner_context,
            abstract_context=abstract_context,
            mapper_context=mapper_context,
            **model_kwargs,
        )
    except (DSLRuntimeError, ValueError) as exc:
        print_cli_exception(query=query, exc=exc, color_mode=color_mode)
        write_dump_file(
            dump_file=dump_file,
            query=query,
            agent_result={"status": "error", "error": str(exc), "exception": exc.__class__.__name__},
            pretty=pretty,
            session_queries=agent.persistence.queries_for_planner(),
        )
        return False

    write_dump_file(
        dump_file=dump_file,
        query=query,
        agent_result=result,
        pretty=pretty,
        session_queries=agent.persistence.queries_for_planner(),
    )
    print_agent_cli_result(
        query=query,
        result=result,
        pretty=pretty,
        color_mode=color_mode,
    )
    return result.succeeded


def main() -> int:
    load_dotenv()
    args = build_parser().parse_args()

    model = create_generator(
        name=args.model,
        provider=args.provider,
        temperature=args.temperature,
    )
    concrete_tools = load_concrete_tool_set(args.concrete_tools_file)
    tool_implementations, tool_import_registry = load_tool_implementations(
        concrete_tools=concrete_tools,
        module_name=args.tool_impl_module,
        module_file=args.tool_impl_file,
    )
    embedding_model = None
    qllm_model = args.qllm_model or args.model
    qllm_provider = (args.qllm_provider or args.provider).strip().lower()
    qllm_client = create_structured_generator(
        name=qllm_model,
        provider=qllm_provider,
        temperature=args.qllm_temperature,
    )
    if args.mode == "abstract":
        embedding_model = create_embedding_generator(
            name=args.embedding_model,
            provider=args.embedding_provider,
        )

    color_mode: ColorMode = args.color  # type: ignore[assignment]
    progress_query_holder: dict[str, str] = {"current": ""}

    def _on_progress(phase: str, payload: dict[str, Any]) -> None:
        print_progress_phase(
            color_mode=color_mode,
            phase=phase,
            payload=payload,
            pretty=args.pretty,
            current_query=progress_query_holder.get("current") or None,
        )

    agent = Agent(
        model=model,
        concrete_tools=concrete_tools,
        tool_implementations=tool_implementations,
        tool_import_registry=tool_import_registry,
        qllm_client=qllm_client,
        embedding_model=embedding_model,
        ifc_config_path=args.ifc_config_path,
        mode=args.mode,
        planner_sees_artifact_values=args.planner_sees_artifact_values,
        on_progress=None if args.no_step_progress else _on_progress,
    )
    seed_persistence(agent, args.seed_artifacts_file)

    model_kwargs: dict[str, Any] = {}
    if args.max_tokens is not None:
        model_kwargs["max_tokens"] = args.max_tokens

    if not args.query:
        while True:
            user_query = input("> ").strip()
            if not user_query:
                continue
            if user_query.lower() in {"exit", "quit"}:
                break
            _run_query(
                agent=agent,
                query=user_query,
                dump_file=args.dump_file,
                model_kwargs=model_kwargs,
                planner_context=args.planner_context,
                abstract_context=args.abstract_context,
                mapper_context=args.mapper_context,
                pretty=args.pretty,
                color_mode=color_mode,
                progress_query_holder=progress_query_holder,
            )
        return 0

    ok = _run_query(
        agent=agent,
        query=args.query,
        dump_file=args.dump_file,
        model_kwargs=model_kwargs,
        planner_context=args.planner_context,
        abstract_context=args.abstract_context,
        mapper_context=args.mapper_context,
        pretty=args.pretty,
        color_mode=color_mode,
        progress_query_holder=progress_query_holder,
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
