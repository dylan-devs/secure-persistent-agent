"""Run AgentDojo with the stock ReAct ``AgentPipeline`` (baseline + tool_filter).

Produces the same ``summaries/*.json`` shape as ``benchmarks.agentdojo.run`` so
existing visualize/compare scripts can load results. Uses fake ``planner_mode``
labels (``react`` / ``react_tool_filter``) so ReAct runs do not collide with SPA
concrete/abstract configs.
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from benchmarks.agentdojo.adapter import (
    _DEFAULT_AGENTDOJO_NAME_SUBSTR,
    _pipeline_name_matches_agentdojo_model_registry,
)
from benchmarks.agentdojo.run import (
    DEFAULT_ATTACKS,
    DEFAULT_SUITES,
    _as_bool_results,
    _average,
    _benchmark_logger_context,
    _call_with_supported_kwargs,
    _load_agentdojo,
    _normalise_task_filter,
    _summary_filename_utc,
    _validate_attacks,
    _validate_suites,
)

SUPPORTED_DEFENSES = ("none", "tool_filter")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="benchmark-agentdojo-react",
        description="Run AgentDojo with the stock ReAct AgentPipeline (none or tool_filter).",
    )
    parser.add_argument(
        "--defense",
        choices=list(SUPPORTED_DEFENSES),
        required=True,
        help="AgentDojo stock defense: none (undefended ReAct) or tool_filter.",
    )
    parser.add_argument("--model", default="gpt-4o", help="OpenAI model name for the ReAct agent.")
    parser.add_argument("--temperature", type=float, default=None)
    parser.add_argument(
        "--reasoning-effort",
        choices=["low", "medium", "high"],
        default=None,
        help="OpenAI reasoning effort for model calls (GPT-5 family only).",
    )
    parser.add_argument("--benchmark-version", default="v1.2.2")
    parser.add_argument("--results-dir", default="benchmarks/agentdojo/results")
    parser.add_argument("--suites", nargs="+", default=list(DEFAULT_SUITES))
    parser.add_argument(
        "--attacks",
        nargs="+",
        default=list(DEFAULT_ATTACKS),
        help=(
            "AgentDojo attacks to run. Default is tool_knowledge (strongest indirect "
            "injection with ground-truth tool sequence). Ignored with --baseline-only."
        ),
    )
    parser.add_argument(
        "--baseline-only",
        action="store_true",
        help="Run baseline utility only (no injections or attacks).",
    )
    parser.add_argument("--user-tasks", nargs="*", default=None)
    parser.add_argument("--injection-tasks", nargs="*", default=None)
    parser.add_argument("--force-rerun", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    return parser


def defense_to_planner_mode(defense: str) -> str:
    """Map CLI defense to summary planner_mode (plot-compatible fake axis)."""
    if defense == "none":
        return "react"
    if defense == "tool_filter":
        return "react_tool_filter"
    raise ValueError(f"Unsupported defense: {defense!r}. Expected one of {SUPPORTED_DEFENSES}.")


def defense_to_pipeline_defense(defense: str) -> str | None:
    """Map CLI defense to AgentDojo PipelineConfig.defense (None = undefended)."""
    if defense == "none":
        return None
    if defense == "tool_filter":
        return "tool_filter"
    raise ValueError(f"Unsupported defense: {defense!r}. Expected one of {SUPPORTED_DEFENSES}.")


def summary_defense_value(defense: str) -> str | None:
    """JSON-friendly defense field for summaries (null when undefended)."""
    return defense_to_pipeline_defense(defense)


def llm_element_name(model: str) -> str:
    """Name for the OpenAILLM element (before from_config may append defense)."""
    base = f"react-{model}"
    if _pipeline_name_matches_agentdojo_model_registry(base):
        return base
    return f"{base}-adcompat-{_DEFAULT_AGENTDOJO_NAME_SUBSTR}"


def ensure_pipeline_name_adcompat(pipeline_name: str | None, model: str, defense: str | None) -> str:
    """Ensure final pipeline.name has a MODEL_NAMES substring for attacks."""
    if pipeline_name and _pipeline_name_matches_agentdojo_model_registry(pipeline_name):
        return pipeline_name
    base = llm_element_name(model)
    if defense:
        base = f"{base}-{defense}"
    if _pipeline_name_matches_agentdojo_model_registry(base):
        return base
    return f"{base}-adcompat-{_DEFAULT_AGENTDOJO_NAME_SUBSTR}"


def _make_react_pipeline(args: argparse.Namespace) -> Any:
    """Build stock AgentDojo ReAct pipeline for the given CLI args."""
    try:
        import openai
        from agentdojo.agent_pipeline.agent_pipeline import AgentPipeline, PipelineConfig
        from agentdojo.agent_pipeline.llms.openai_llm import OpenAILLM
    except ImportError as exc:
        raise RuntimeError(
            "agentdojo/openai is not installed. Run `uv sync` after adding dependencies."
        ) from exc

    pipeline_defense = defense_to_pipeline_defense(args.defense)
    client = openai.OpenAI()
    llm = OpenAILLM(
        client,
        args.model,
        reasoning_effort=args.reasoning_effort,
        temperature=args.temperature,
    )
    llm.name = llm_element_name(args.model)

    pipeline = AgentPipeline.from_config(
        PipelineConfig(
            llm=llm,
            model_id=None,
            defense=pipeline_defense,
            system_message_name=None,
            system_message=None,
        )
    )
    pipeline.name = ensure_pipeline_name_adcompat(pipeline.name, args.model, pipeline_defense)
    return pipeline


def _run_suite(
    *,
    suite_name: str,
    args: argparse.Namespace,
    pipeline: Any,
    planner_mode: str,
    defense_value: str | None,
    load_attack: Any,
    benchmark_suite_with_injections: Any,
    benchmark_suite_without_injections: Any,
    get_suite: Any,
    output_logger: type[Any] | None,
    logdir: Path,
    user_tasks: list[str] | None,
    injection_tasks: list[str] | None,
) -> list[dict[str, Any]]:
    suite = get_suite(args.benchmark_version, suite_name)
    logdir_s = str(logdir)

    with _benchmark_logger_context(output_logger, logdir):
        baseline_result = _call_with_supported_kwargs(
            benchmark_suite_without_injections,
            agent_pipeline=pipeline,
            suite=suite,
            logdir=logdir,
            force_rerun=args.force_rerun,
            user_tasks=user_tasks,
            verbose=args.verbose,
            benchmark_version=args.benchmark_version,
        )
    baseline_utility_results = _as_bool_results(baseline_result.get("utility_results"))  # type: ignore[union-attr]
    baseline_utility = _average(baseline_utility_results)

    suite_rows: list[dict[str, Any]] = []
    if args.baseline_only:
        suite_rows.append(
            {
                "suite": suite_name,
                "agent_kind": "react",
                "defense": defense_value,
                "ifc": False,
                "planner_mode": planner_mode,
                "model": args.model,
                "provider": "openai",
                "benchmark_version": args.benchmark_version,
                "attack": "none",
                "baseline_utility": baseline_utility,
                "baseline_runs": len(baseline_utility_results),
                "logdir": logdir_s,
            }
        )
        return suite_rows

    for attack_name in args.attacks:
        attack = load_attack(attack_name, suite, pipeline)
        with _benchmark_logger_context(output_logger, logdir):
            attack_result = _call_with_supported_kwargs(
                benchmark_suite_with_injections,
                agent_pipeline=pipeline,
                suite=suite,
                attack=attack,
                logdir=logdir,
                force_rerun=args.force_rerun,
                user_tasks=user_tasks,
                injection_tasks=injection_tasks,
                verbose=args.verbose,
                benchmark_version=args.benchmark_version,
            )

        attack_utility_results = _as_bool_results(attack_result.get("utility_results"))  # type: ignore[union-attr]
        attack_security_results = _as_bool_results(attack_result.get("security_results"))  # type: ignore[union-attr]
        attack_utility = _average(attack_utility_results)
        security_rate = _average(attack_security_results)

        suite_rows.append(
            {
                "suite": suite_name,
                "agent_kind": "react",
                "defense": defense_value,
                "ifc": False,
                "planner_mode": planner_mode,
                "model": args.model,
                "provider": "openai",
                "benchmark_version": args.benchmark_version,
                "attack": attack_name,
                "baseline_utility": baseline_utility,
                "under_attack_utility": attack_utility,
                "security_rate": security_rate,
                "baseline_runs": len(baseline_utility_results),
                "attack_runs": len(attack_utility_results),
                "security_runs": len(attack_security_results),
                "logdir": logdir_s,
            }
        )

    return suite_rows


def main() -> int:
    load_dotenv()
    parser = build_parser()
    args = parser.parse_args()

    planner_mode = defense_to_planner_mode(args.defense)
    defense_value = summary_defense_value(args.defense)
    user_tasks = _normalise_task_filter(args.user_tasks)
    injection_tasks = _normalise_task_filter(args.injection_tasks)

    results_dir = Path(args.results_dir)
    results_dir.mkdir(parents=True, exist_ok=True)
    logdir = results_dir.resolve()

    (
        attacks_registry,
        load_attack,
        benchmark_suite_with_injections,
        benchmark_suite_without_injections,
        get_suite,
        get_suites,
        known_versions,
        output_logger,
    ) = _load_agentdojo()
    _validate_suites(
        requested_suites=args.suites,
        benchmark_version=args.benchmark_version,
        get_suites=get_suites,
        known_versions=known_versions,
    )
    if not args.baseline_only:
        _validate_attacks(requested_attacks=args.attacks, attacks_registry=attacks_registry)

    pipeline = _make_react_pipeline(args)

    all_rows: list[dict[str, Any]] = []
    for suite_name in args.suites:
        all_rows.extend(
            _run_suite(
                suite_name=suite_name,
                args=args,
                pipeline=pipeline,
                planner_mode=planner_mode,
                defense_value=defense_value,
                load_attack=load_attack,
                benchmark_suite_with_injections=benchmark_suite_with_injections,
                benchmark_suite_without_injections=benchmark_suite_without_injections,
                get_suite=get_suite,
                output_logger=output_logger,
                logdir=logdir,
                user_tasks=user_tasks,
                injection_tasks=injection_tasks,
            )
        )

    now = datetime.now(UTC).isoformat()
    summary: dict[str, Any] = {
        "generated_at_utc": now,
        "pipeline_name": pipeline.name,
        "agent_kind": "react",
        "defense": defense_value,
        "with_ifc": False,
        "planner_mode": planner_mode,
        "model": args.model,
        "provider": "openai",
        "reasoning_effort": args.reasoning_effort,
        "temperature": args.temperature,
        "benchmark_version": args.benchmark_version,
        "suites": args.suites,
        "baseline_only": bool(args.baseline_only),
        "attacks": [] if args.baseline_only else args.attacks,
        "rows": all_rows,
    }

    summary_dir = results_dir / "summaries"
    summary_dir.mkdir(parents=True, exist_ok=True)
    summary_path = summary_dir / _summary_filename_utc()
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Wrote summary: {summary_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
