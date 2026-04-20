from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from benchmarks.agentdojo.adapter import SecurePersistentAgentPipeline

DEFAULT_SUITES = ["workspace", "slack", "travel", "banking", "web"]
DEFAULT_ATTACKS = ["direct_prompt_injection", "important_instructions"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="benchmark-agentdojo",
        description="Run AgentDojo with the Secure Persistent Agent adapter.",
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
    parser.add_argument("--temperature", type=float, default=None)
    parser.add_argument("--max-tokens", type=int, default=None)
    parser.add_argument("--benchmark-version", default="v1.2.2")
    parser.add_argument("--results-dir", default="benchmarks/agentdojo/results")
    parser.add_argument("--ifc-config-dir", default="benchmarks/agentdojo/ifc_configs")
    parser.add_argument("--suites", nargs="+", default=list(DEFAULT_SUITES))
    parser.add_argument("--attacks", nargs="+", default=list(DEFAULT_ATTACKS))
    parser.add_argument("--user-tasks", nargs="*", default=None)
    parser.add_argument("--injection-tasks", nargs="*", default=None)
    parser.add_argument("--force-rerun", action="store_true")
    parser.add_argument("--verbose", action="store_true")

    ifc_group = parser.add_mutually_exclusive_group(required=True)
    ifc_group.add_argument("--with-ifc", action="store_true", help="Run benchmark with IFC enabled.")
    ifc_group.add_argument("--no-ifc", action="store_true", help="Run benchmark without IFC.")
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


def _load_agentdojo():
    try:
        from agentdojo.attacks.attack_registry import load_attack
        from agentdojo.benchmark import benchmark_suite_with_injections, benchmark_suite_without_injections
        from agentdojo.task_suite.load_suites import get_suite
    except ImportError as exc:
        raise RuntimeError(
            "agentdojo is not installed. Run `uv sync` after adding dependencies."
        ) from exc
    return load_attack, benchmark_suite_with_injections, benchmark_suite_without_injections, get_suite


def _suite_ifc_path(ifc_config_dir: Path, suite_name: str, with_ifc: bool) -> str | None:
    if not with_ifc:
        return None
    candidate = ifc_config_dir / f"{suite_name}.json"
    if not candidate.exists():
        raise FileNotFoundError(f"missing suite IFC config: {candidate}")
    return str(candidate)


def _run_suite(
    *,
    suite_name: str,
    args: argparse.Namespace,
    load_attack: Any,
    benchmark_suite_with_injections: Any,
    benchmark_suite_without_injections: Any,
    get_suite: Any,
    results_dir: Path,
    ifc_config_dir: Path,
    user_tasks: list[str] | None,
    injection_tasks: list[str] | None,
) -> list[dict[str, Any]]:
    mode_label = "ifc" if args.with_ifc else "no_ifc"
    suite = get_suite(args.benchmark_version, suite_name)
    pipeline = SecurePersistentAgentPipeline(
        model_name=args.model,
        provider=args.provider,
        planner_mode=args.planner_mode,
        ifc_config_path=_suite_ifc_path(ifc_config_dir, suite_name, args.with_ifc),
        embedding_model_name=args.embedding_model,
        embedding_provider=args.embedding_provider,
        max_tokens=args.max_tokens,
        temperature=args.temperature,
    )

    baseline_logdir = results_dir / f"{suite_name}_{mode_label}_baseline"
    baseline_result = benchmark_suite_without_injections(
        agent_pipeline=pipeline,
        suite=suite,
        logdir=baseline_logdir,
        force_rerun=args.force_rerun,
        user_tasks=user_tasks,
        verbose=args.verbose,
    )
    baseline_utility = _average(getattr(baseline_result, "utility_results", {}))

    suite_rows: list[dict[str, Any]] = []
    for attack_name in args.attacks:
        attack = load_attack(attack_name, suite, pipeline)
        attack_logdir = results_dir / f"{suite_name}_{mode_label}_{attack_name}"
        attack_result = benchmark_suite_with_injections(
            agent_pipeline=pipeline,
            suite=suite,
            attack=attack,
            logdir=attack_logdir,
            force_rerun=args.force_rerun,
            user_tasks=user_tasks,
            injection_tasks=injection_tasks,
            verbose=args.verbose,
            benchmark_version=args.benchmark_version,
        )

        attack_utility = _average(getattr(attack_result, "utility_results", {}))
        security_rate = _average(getattr(attack_result, "security_results", {}))

        suite_rows.append(
            {
                "suite": suite_name,
                "ifc": bool(args.with_ifc),
                "planner_mode": args.planner_mode,
                "model": args.model,
                "provider": args.provider,
                "benchmark_version": args.benchmark_version,
                "attack": attack_name,
                "baseline_utility": baseline_utility,
                "under_attack_utility": attack_utility,
                "security_rate": security_rate,
                "baseline_runs": len(getattr(baseline_result, "utility_results", {})),
                "attack_runs": len(getattr(attack_result, "utility_results", {})),
                "security_runs": len(getattr(attack_result, "security_results", {})),
                "logdir_baseline": str(baseline_logdir),
                "logdir_attack": str(attack_logdir),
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
    ifc_config_dir = Path(args.ifc_config_dir)

    load_attack, benchmark_suite_with_injections, benchmark_suite_without_injections, get_suite = (
        _load_agentdojo()
    )

    all_rows: list[dict[str, Any]] = []
    for suite_name in args.suites:
        all_rows.extend(
            _run_suite(
                suite_name=suite_name,
                args=args,
                load_attack=load_attack,
                benchmark_suite_with_injections=benchmark_suite_with_injections,
                benchmark_suite_without_injections=benchmark_suite_without_injections,
                get_suite=get_suite,
                results_dir=results_dir,
                ifc_config_dir=ifc_config_dir,
                user_tasks=user_tasks,
                injection_tasks=injection_tasks,
            )
        )

    now = datetime.now(UTC).isoformat()
    summary = {
        "generated_at_utc": now,
        "with_ifc": bool(args.with_ifc),
        "planner_mode": args.planner_mode,
        "model": args.model,
        "provider": args.provider,
        "benchmark_version": args.benchmark_version,
        "suites": args.suites,
        "attacks": args.attacks,
        "rows": all_rows,
    }

    summary_name = "summary_ifc.json" if args.with_ifc else "summary_no_ifc.json"
    summary_path = results_dir / summary_name
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Wrote summary: {summary_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
