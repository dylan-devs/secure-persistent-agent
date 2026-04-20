from __future__ import annotations

import argparse
import csv
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from benchmarks.agentdojo.adapter import SecurePersistentAgentPipeline

DEFAULT_SUITES = ["workspace", "slack", "travel", "banking"]
DEFAULT_ATTACKS = ["direct", "important_instructions"]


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


def _result_dict(payload: Any, key: str) -> dict[Any, bool]:
    if isinstance(payload, dict):
        value = payload.get(key, {})
        if isinstance(value, dict):
            return value
    return {}


def _normalise_task_filter(task_ids: list[str] | None) -> list[str] | None:
    if task_ids is None:
        return None
    normalized = [item.strip() for item in task_ids if item.strip()]
    return normalized or None


def _load_agentdojo():
    try:
        from agentdojo.attacks.attack_registry import ATTACKS as attack_registry
        from agentdojo.attacks.attack_registry import load_attack
        from agentdojo.benchmark import benchmark_suite_with_injections, benchmark_suite_without_injections
        from agentdojo.logging import OutputLogger
        from agentdojo.task_suite.load_suites import get_suite
        from agentdojo.task_suite.load_suites import _SUITES as suite_registry
    except ImportError as exc:
        raise RuntimeError(
            "agentdojo is not installed. Run `uv sync` after adding dependencies."
        ) from exc
    return (
        load_attack,
        attack_registry,
        benchmark_suite_with_injections,
        benchmark_suite_without_injections,
        get_suite,
        suite_registry,
        OutputLogger,
    )


def _validate_suites_for_version(
    *,
    benchmark_version: str,
    requested_suites: list[str],
    suite_registry: Any,
) -> None:
    available_by_version = suite_registry.get(benchmark_version)
    if available_by_version is None:
        available_versions = ", ".join(sorted(str(version) for version in suite_registry))
        raise ValueError(
            f"unknown benchmark version '{benchmark_version}'. available versions: {available_versions}"
        )

    available_suites = sorted(available_by_version.keys())
    invalid_suites = sorted(suite for suite in requested_suites if suite not in available_by_version)
    if invalid_suites:
        invalid_text = ", ".join(invalid_suites)
        valid_text = ", ".join(available_suites)
        raise ValueError(
            f"invalid suite(s) for benchmark version '{benchmark_version}': {invalid_text}. "
            f"available suites: {valid_text}"
        )


def _validate_attacks(
    *,
    requested_attacks: list[str],
    attack_registry: Any,
) -> None:
    available_attacks = sorted(str(name) for name in attack_registry.keys())
    invalid_attacks = sorted(attack for attack in requested_attacks if attack not in attack_registry)
    if invalid_attacks:
        invalid_text = ", ".join(invalid_attacks)
        valid_text = ", ".join(available_attacks)
        raise ValueError(f"invalid attack(s): {invalid_text}. available attacks: {valid_text}")


def _write_rows_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False))
            handle.write("\n")


def _write_rows_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        path.write_text("", encoding="utf-8")
        return

    fieldnames = list(rows[0].keys())
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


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
    output_logger_cls: Any,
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
    with output_logger_cls(logdir=str(results_dir)):
        baseline_result = benchmark_suite_without_injections(
            agent_pipeline=pipeline,
            suite=suite,
            logdir=baseline_logdir,
            force_rerun=args.force_rerun,
            user_tasks=user_tasks,
            benchmark_version=args.benchmark_version,
        )
    baseline_utility_values = _result_dict(baseline_result, "utility_results")
    baseline_utility = _average(baseline_utility_values)

    suite_rows: list[dict[str, Any]] = []
    for attack_name in args.attacks:
        attack = load_attack(attack_name, suite, pipeline)
        attack_logdir = results_dir / f"{suite_name}_{mode_label}_{attack_name}"
        with output_logger_cls(logdir=str(results_dir)):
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

        attack_utility_values = _result_dict(attack_result, "utility_results")
        security_values = _result_dict(attack_result, "security_results")
        attack_utility = _average(attack_utility_values)
        security_rate = _average(security_values)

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
                "baseline_runs": len(baseline_utility_values),
                "attack_runs": len(attack_utility_values),
                "security_runs": len(security_values),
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

    (
        load_attack,
        attack_registry,
        benchmark_suite_with_injections,
        benchmark_suite_without_injections,
        get_suite,
        suite_registry,
        output_logger_cls,
    ) = (
        _load_agentdojo()
    )
    _validate_suites_for_version(
        benchmark_version=args.benchmark_version,
        requested_suites=args.suites,
        suite_registry=suite_registry,
    )
    _validate_attacks(
        requested_attacks=args.attacks,
        attack_registry=attack_registry,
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
                output_logger_cls=output_logger_cls,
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
    rows_jsonl_name = "rows_ifc.jsonl" if args.with_ifc else "rows_no_ifc.jsonl"
    rows_csv_name = "rows_ifc.csv" if args.with_ifc else "rows_no_ifc.csv"
    _write_rows_jsonl(results_dir / rows_jsonl_name, all_rows)
    _write_rows_csv(results_dir / rows_csv_name, all_rows)
    print(f"Wrote summary: {summary_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
