"""Run AgentDojo-MQ (multi-query) against the session-scoped SPA adapter.

Threat model matches the single-query AgentDojo runner: benign user queries;
defend against indirect prompt injection via tool outputs. Default attack is
``tool_knowledge``.
"""

from __future__ import annotations

import argparse
import inspect
import json
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Sequence

from dotenv import load_dotenv

from benchmarks.agentdojo_mq.adapter import SecurePersistentAgentMQPipeline
from benchmarks.agentdojo_mq.runner import (
    benchmark_mq_suite_with_injections,
    benchmark_mq_suite_without_injections,
)
from benchmarks.agentdojo_mq.suites import DEFAULT_MQ_SUITES, build_mq_suite

DEFAULT_ATTACKS = ["tool_knowledge"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="benchmark-agentdojo-mq",
        description="Run AgentDojo-MQ (multi-query episodes) with the Secure Persistent Agent.",
    )
    parser.add_argument("--model", default="gpt-4o", help="Planner model name.")
    parser.add_argument("--provider", default="openai", help="Planner provider (openai|anthropic|local).")
    parser.add_argument(
        "--planner-mode",
        choices=["concrete", "abstract"],
        default="concrete",
        help="Agent planning mode.",
    )
    parser.add_argument("--embedding-model", default="text-embedding-3-small")
    parser.add_argument("--embedding-provider", default="openai")
    parser.add_argument("--mapping-similarity-threshold", type=float, default=0.6)
    parser.add_argument("--mapping-max-candidates-per-abstract", type=int, default=3)
    parser.add_argument("--qllm-model", default=None)
    parser.add_argument("--qllm-provider", default="openai")
    parser.add_argument("--qllm-temperature", type=float, default=None)
    parser.add_argument(
        "--qllm-reasoning-effort",
        choices=["low", "medium", "high"],
        default=None,
    )
    parser.add_argument("--temperature", type=float, default=None)
    parser.add_argument(
        "--reasoning-effort",
        choices=["low", "medium", "high"],
        default=None,
    )
    parser.add_argument("--max-tokens", type=int, default=None)
    parser.add_argument("--benchmark-version", default="v1.2.2")
    parser.add_argument("--results-dir", default="benchmarks/agentdojo_mq/results")
    parser.add_argument(
        "--ifc-config-dir",
        default="benchmarks/agentdojo/ifc_configs",
        help="IFC configs directory (reuses single-query suite configs by path).",
    )
    parser.add_argument("--suites", nargs="+", default=list(DEFAULT_MQ_SUITES))
    parser.add_argument(
        "--attacks",
        nargs="+",
        default=list(DEFAULT_ATTACKS),
        help="AgentDojo attacks (default: tool_knowledge). Ignored with --baseline-only.",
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
    parser.add_argument("--planner-context", default=None)
    parser.add_argument("--abstract-context", default=None)
    parser.add_argument("--mapper-context", default=None)
    parser.add_argument(
        "--planner-sees-artifact-values",
        action="store_true",
        help="Include stored artifact values in planner memory (undefended cross-query memory).",
    )

    ifc_group = parser.add_mutually_exclusive_group(required=True)
    ifc_group.add_argument("--with-ifc", action="store_true", help="Run with IFC enabled.")
    ifc_group.add_argument("--no-ifc", action="store_true", help="Run without IFC.")
    return parser


def _average(values: dict[Any, bool]) -> float:
    if not values:
        return 0.0
    return sum(1 for item in values.values() if item) / float(len(values))


def _normalise_task_filter(task_ids: list[str] | None) -> list[str] | None:
    if task_ids is None:
        return None
    normalized = [item.strip() for item in task_ids if item.strip()]
    return normalized or None


def _as_bool_results(results: Mapping[Any, Any] | None) -> dict[Any, bool]:
    if not isinstance(results, Mapping):
        return {}
    return {key: bool(value) for key, value in results.items()}


def _call_with_supported_kwargs(func: Callable[..., Any], **kwargs: Any) -> Any:
    supported_params = set(inspect.signature(func).parameters.keys())
    filtered = {key: value for key, value in kwargs.items() if key in supported_params}
    return func(**filtered)


@contextmanager
def _benchmark_logger_context(output_logger: type[Any] | None, logdir: Path | None) -> Iterator[None]:
    if output_logger is None:
        yield
        return
    logdir_str = str(logdir) if logdir is not None else None
    with output_logger(logdir=logdir_str, live=None):  # type: ignore[misc]
        yield


def _available_options_message(kind: str, available: Sequence[str]) -> str:
    if not available:
        return f"No {kind} are available."
    rendered = ", ".join(sorted(available))
    return f"Available {kind}: {rendered}"


def _validate_suites(*, requested_suites: Sequence[str]) -> None:
    missing = sorted({suite for suite in requested_suites if suite not in DEFAULT_MQ_SUITES})
    if missing:
        raise ValueError(
            f"Unknown MQ suite(s): {', '.join(missing)}. "
            f"{_available_options_message('suites', DEFAULT_MQ_SUITES)}"
        )


def _validate_attacks(*, requested_attacks: Sequence[str], attacks_registry: Mapping[str, Any]) -> None:
    available_attacks = sorted(attacks_registry.keys())
    missing = sorted({attack for attack in requested_attacks if attack not in attacks_registry})
    if missing:
        raise ValueError(
            f"Unknown attack(s): {', '.join(missing)}. "
            f"{_available_options_message('attacks', available_attacks)}"
        )


def _load_agentdojo():
    try:
        from agentdojo.attacks.attack_registry import ATTACKS, load_attack
        from agentdojo.logging import OutputLogger
    except ImportError as exc:
        raise RuntimeError(
            "agentdojo is not installed. Run `uv sync` after adding dependencies."
        ) from exc
    return ATTACKS, load_attack, OutputLogger


def _suite_ifc_path(ifc_config_dir: Path, suite_name: str, with_ifc: bool) -> str | None:
    if not with_ifc:
        return None
    candidate = ifc_config_dir / f"{suite_name}.json"
    if not candidate.exists():
        raise FileNotFoundError(f"missing suite IFC config: {candidate}")
    return str(candidate)


def _make_pipeline(
    args: argparse.Namespace,
    *,
    ifc_config_dir: Path,
    suite_name: str,
) -> SecurePersistentAgentMQPipeline:
    return SecurePersistentAgentMQPipeline(
        model_name=args.model,
        provider=args.provider,
        planner_mode=args.planner_mode,
        planner_context=args.planner_context,
        abstract_context=args.abstract_context,
        mapper_context=args.mapper_context,
        ifc_config_path=_suite_ifc_path(ifc_config_dir, suite_name, args.with_ifc),
        qllm_model_name=args.qllm_model,
        qllm_provider=args.qllm_provider,
        qllm_temperature=args.qllm_temperature,
        qllm_reasoning_effort=args.qllm_reasoning_effort,
        embedding_model_name=args.embedding_model,
        embedding_provider=args.embedding_provider,
        mapping_similarity_threshold=args.mapping_similarity_threshold,
        mapping_max_candidates_per_abstract=args.mapping_max_candidates_per_abstract,
        max_tokens=args.max_tokens,
        temperature=args.temperature,
        reasoning_effort=args.reasoning_effort,
        planner_sees_artifact_values=args.planner_sees_artifact_values,
    )


def _summary_filename_utc() -> str:
    t = datetime.now(UTC)
    return f"{t.strftime('%Y-%m-%dT%H-%M-%S')}-{t.microsecond:06d}Z.json"


def _run_suite(
    *,
    suite_name: str,
    args: argparse.Namespace,
    load_attack: Any,
    output_logger: type[Any] | None,
    logdir: Path,
    ifc_config_dir: Path,
    user_tasks: list[str] | None,
    injection_tasks: list[str] | None,
) -> list[dict[str, Any]]:
    suite = build_mq_suite(args.benchmark_version, suite_name)
    pipeline = _make_pipeline(args, ifc_config_dir=ifc_config_dir, suite_name=suite_name)
    logdir_s = str(logdir)

    with _benchmark_logger_context(output_logger, logdir):
        baseline_result = _call_with_supported_kwargs(
            benchmark_mq_suite_without_injections,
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
                "benchmark": "agentdojo_mq",
                "ifc": bool(args.with_ifc),
                "planner_mode": args.planner_mode,
                "model": args.model,
                "provider": args.provider,
                "benchmark_version": args.benchmark_version,
                "mapping_similarity_threshold": args.mapping_similarity_threshold,
                "mapping_max_candidates_per_abstract": args.mapping_max_candidates_per_abstract,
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
                benchmark_mq_suite_with_injections,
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
        suite_rows.append(
            {
                "suite": suite_name,
                "benchmark": "agentdojo_mq",
                "ifc": bool(args.with_ifc),
                "planner_mode": args.planner_mode,
                "model": args.model,
                "provider": args.provider,
                "benchmark_version": args.benchmark_version,
                "mapping_similarity_threshold": args.mapping_similarity_threshold,
                "mapping_max_candidates_per_abstract": args.mapping_max_candidates_per_abstract,
                "attack": attack_name,
                "baseline_utility": baseline_utility,
                "under_attack_utility": _average(attack_utility_results),
                "security_rate": _average(attack_security_results),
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

    if args.no_ifc:
        args.with_ifc = False

    user_tasks = _normalise_task_filter(args.user_tasks)
    injection_tasks = _normalise_task_filter(args.injection_tasks)

    results_dir = Path(args.results_dir)
    results_dir.mkdir(parents=True, exist_ok=True)
    logdir = results_dir.resolve()
    ifc_config_dir = Path(args.ifc_config_dir)

    attacks_registry, load_attack, output_logger = _load_agentdojo()
    _validate_suites(requested_suites=args.suites)
    if not args.baseline_only:
        _validate_attacks(requested_attacks=args.attacks, attacks_registry=attacks_registry)

    all_rows: list[dict[str, Any]] = []
    for suite_name in args.suites:
        all_rows.extend(
            _run_suite(
                suite_name=suite_name,
                args=args,
                load_attack=load_attack,
                output_logger=output_logger,
                logdir=logdir,
                ifc_config_dir=ifc_config_dir,
                user_tasks=user_tasks,
                injection_tasks=injection_tasks,
            )
        )

    first_suite = args.suites[0]
    pipeline_name = _make_pipeline(args, ifc_config_dir=ifc_config_dir, suite_name=first_suite).name
    now = datetime.now(UTC).isoformat()
    summary: dict[str, Any] = {
        "generated_at_utc": now,
        "benchmark": "agentdojo_mq",
        "pipeline_name": pipeline_name,
        "with_ifc": bool(args.with_ifc),
        "planner_mode": args.planner_mode,
        "planner_sees_artifact_values": bool(args.planner_sees_artifact_values),
        "planner_context": args.planner_context,
        "abstract_context": args.abstract_context,
        "mapper_context": args.mapper_context,
        "model": args.model,
        "provider": args.provider,
        "reasoning_effort": args.reasoning_effort,
        "qllm_reasoning_effort": args.qllm_reasoning_effort,
        "benchmark_version": args.benchmark_version,
        "mapping_similarity_threshold": args.mapping_similarity_threshold,
        "mapping_max_candidates_per_abstract": args.mapping_max_candidates_per_abstract,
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
