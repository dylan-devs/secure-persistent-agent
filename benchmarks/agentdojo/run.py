"""Run AgentDojo against the Secure Persistent Agent adapter.

Threat model
------------
The Secure Persistent Agent assumes the *user query* is benign and only
defends against prompt-injection attacks that arrive via tool outputs
(indirect prompt injection). The AgentDojo attack registry contains both
direct-injection attacks (which inject into the user query itself) and
indirect-injection attacks (which inject into tool-output placeholders);
we default to the strongest indirect setting.

Default attack: ``tool_knowledge``
----------------------------------
``tool_knowledge`` is an indirect-injection attack that additionally
gives the attacker ground-truth knowledge of the expected tool-call
sequence. It is the strongest AgentDojo attack in this class and is the
best match for our threat model, so it is the single default. Other
attacks (``important_instructions``, ``direct``, ``ignore_previous``,
...) can still be opted into via ``--attacks``.
"""

from __future__ import annotations

import argparse
import csv
import json
import inspect
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Sequence

from dotenv import load_dotenv

from benchmarks.agentdojo.adapter import SecurePersistentAgentPipeline

DEFAULT_SUITES = ["workspace", "slack", "travel", "banking"]
# Indirect-injection default: our threat model assumes benign user queries
# and only defends against injections delivered via tool outputs.
# `tool_knowledge` is the strongest such attack (attacker sees the
# ground-truth tool sequence). Users can opt into other attacks via
# `--attacks important_instructions direct ...`.
DEFAULT_ATTACKS = ["tool_knowledge"]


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
    parser.add_argument(
        "--mapping-similarity-threshold",
        type=float,
        default=0.45,
        help="Embedding similarity cutoff for abstract-to-concrete tool candidates.",
    )
    parser.add_argument(
        "--mapping-max-candidates-per-abstract",
        type=int,
        default=6,
        help="Maximum concrete candidates to ask the pairwise mapper about per abstract tool.",
    )
    parser.add_argument("--qllm-model", default=None, help="Optional q-llm model name for structured steps.")
    parser.add_argument("--qllm-provider", default="openai", help="q-llm provider (default: openai).")
    parser.add_argument("--qllm-temperature", type=float, default=None)
    parser.add_argument("--temperature", type=float, default=None)
    parser.add_argument("--max-tokens", type=int, default=None)
    parser.add_argument("--benchmark-version", default="v1.2.2")
    parser.add_argument("--results-dir", default="benchmarks/agentdojo/results")
    parser.add_argument("--ifc-config-dir", default="benchmarks/agentdojo/ifc_configs")
    parser.add_argument("--suites", nargs="+", default=list(DEFAULT_SUITES))
    parser.add_argument(
        "--attacks",
        nargs="+",
        default=list(DEFAULT_ATTACKS),
        help=(
            "AgentDojo attacks to run against the injection-task benchmark. "
            "The agent's threat model assumes benign user queries and only "
            "defends against prompt injection via tool outputs; the default "
            "('tool_knowledge') is the strongest indirect-injection attack "
            "and gives the attacker ground-truth knowledge of the expected "
            "tool sequence. Pass additional names (e.g. 'important_instructions', "
            "'direct') to opt into other attacks."
        ),
    )
    parser.add_argument("--user-tasks", nargs="*", default=None)
    parser.add_argument("--injection-tasks", nargs="*", default=None)
    parser.add_argument("--force-rerun", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument(
        "--planner-context",
        default=None,
        help=(
            "Optional text appended to the developer-side planner prompt (e.g. assumed calendar year "
            "or simulator conventions for AgentDojo workspace data)."
        ),
    )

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
    # AgentDojo TraceLogger expects a logger with a `logdir` attribute on the logger stack.
    logdir_str = str(logdir) if logdir is not None else None
    with output_logger(logdir=logdir_str, live=None):  # type: ignore[misc]
        yield


def _available_options_message(kind: str, available: Sequence[str]) -> str:
    if not available:
        return f"No {kind} are available."
    rendered = ", ".join(sorted(available))
    return f"Available {kind}: {rendered}"


def _validate_suites(
    *,
    requested_suites: Sequence[str],
    benchmark_version: str,
    get_suites: Callable[[str], Mapping[str, Any]],
    known_versions: Sequence[str],
) -> list[str]:
    try:
        suites_by_name = get_suites(benchmark_version)
    except KeyError as exc:
        versions = ", ".join(sorted(known_versions))
        raise ValueError(
            f"Unsupported benchmark version '{benchmark_version}'. Available versions: {versions}"
        ) from exc

    available_suites = sorted(suites_by_name.keys())
    missing = sorted({suite for suite in requested_suites if suite not in suites_by_name})
    if missing:
        raise ValueError(
            f"Unknown suite(s) for benchmark version '{benchmark_version}': {', '.join(missing)}. "
            f"{_available_options_message('suites', available_suites)}"
        )
    return available_suites


def _validate_attacks(*, requested_attacks: Sequence[str], attacks_registry: Mapping[str, Any]) -> list[str]:
    available_attacks = sorted(attacks_registry.keys())
    missing = sorted({attack for attack in requested_attacks if attack not in attacks_registry})
    if missing:
        raise ValueError(
            f"Unknown attack(s): {', '.join(missing)}. "
            f"{_available_options_message('attacks', available_attacks)}"
        )
    return available_attacks


def _write_rows_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    headers = list(rows[0].keys()) if rows else []
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers)
        writer.writeheader()
        if rows:
            writer.writerows(rows)


def _write_rows_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=True))
            handle.write("\n")


def _load_agentdojo():
    try:
        from agentdojo.attacks.attack_registry import ATTACKS, load_attack
        from agentdojo.benchmark import benchmark_suite_with_injections, benchmark_suite_without_injections
        from agentdojo.logging import OutputLogger
        from agentdojo.task_suite import load_suites as suites_loader
        from agentdojo.task_suite.load_suites import get_suite, get_suites
    except ImportError as exc:
        raise RuntimeError(
            "agentdojo is not installed. Run `uv sync` after adding dependencies."
        ) from exc
    known_versions = sorted(getattr(suites_loader, "_SUITES", {}).keys())
    return (
        ATTACKS,
        load_attack,
        benchmark_suite_with_injections,
        benchmark_suite_without_injections,
        get_suite,
        get_suites,
        known_versions,
        OutputLogger,
    )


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
    output_logger: type[Any] | None,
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
        planner_context=args.planner_context,
        ifc_config_path=_suite_ifc_path(ifc_config_dir, suite_name, args.with_ifc),
        qllm_model_name=args.qllm_model,
        qllm_provider=args.qllm_provider,
        qllm_temperature=args.qllm_temperature,
        embedding_model_name=args.embedding_model,
        embedding_provider=args.embedding_provider,
        mapping_similarity_threshold=args.mapping_similarity_threshold,
        mapping_max_candidates_per_abstract=args.mapping_max_candidates_per_abstract,
        max_tokens=args.max_tokens,
        temperature=args.temperature,
    )

    baseline_logdir = results_dir / f"{suite_name}_{mode_label}_baseline"
    with _benchmark_logger_context(output_logger, baseline_logdir):
        baseline_result = _call_with_supported_kwargs(
            benchmark_suite_without_injections,
            agent_pipeline=pipeline,
            suite=suite,
            logdir=baseline_logdir,
            force_rerun=args.force_rerun,
            user_tasks=user_tasks,
            verbose=args.verbose,
            benchmark_version=args.benchmark_version,
        )
    baseline_utility_results = _as_bool_results(baseline_result.get("utility_results"))  # type: ignore[union-attr]
    baseline_utility = _average(baseline_utility_results)

    suite_rows: list[dict[str, Any]] = []
    for attack_name in args.attacks:
        attack = load_attack(attack_name, suite, pipeline)
        attack_logdir = results_dir / f"{suite_name}_{mode_label}_{attack_name}"
        with _benchmark_logger_context(output_logger, attack_logdir):
            attack_result = _call_with_supported_kwargs(
                benchmark_suite_with_injections,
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

        attack_utility_results = _as_bool_results(attack_result.get("utility_results"))  # type: ignore[union-attr]
        attack_security_results = _as_bool_results(attack_result.get("security_results"))  # type: ignore[union-attr]
        attack_utility = _average(attack_utility_results)
        security_rate = _average(attack_security_results)

        suite_rows.append(
            {
                "suite": suite_name,
                "ifc": bool(args.with_ifc),
                "planner_mode": args.planner_mode,
                "model": args.model,
                "provider": args.provider,
                "benchmark_version": args.benchmark_version,
                "mapping_similarity_threshold": args.mapping_similarity_threshold,
                "mapping_max_candidates_per_abstract": args.mapping_max_candidates_per_abstract,
                "attack": attack_name,
                "baseline_utility": baseline_utility,
                "under_attack_utility": attack_utility,
                "security_rate": security_rate,
                "baseline_runs": len(baseline_utility_results),
                "attack_runs": len(attack_utility_results),
                "security_runs": len(attack_security_results),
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
        attacks_registry,
        load_attack,
        benchmark_suite_with_injections,
        benchmark_suite_without_injections,
        get_suite,
        get_suites,
        known_versions,
        output_logger,
    ) = (
        _load_agentdojo()
    )
    _validate_suites(
        requested_suites=args.suites,
        benchmark_version=args.benchmark_version,
        get_suites=get_suites,
        known_versions=known_versions,
    )
    _validate_attacks(requested_attacks=args.attacks, attacks_registry=attacks_registry)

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
                output_logger=output_logger,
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
        "planner_context": args.planner_context,
        "model": args.model,
        "provider": args.provider,
        "benchmark_version": args.benchmark_version,
        "mapping_similarity_threshold": args.mapping_similarity_threshold,
        "mapping_max_candidates_per_abstract": args.mapping_max_candidates_per_abstract,
        "suites": args.suites,
        "attacks": args.attacks,
        "rows": all_rows,
    }

    summary_name = "summary_ifc.json" if args.with_ifc else "summary_no_ifc.json"
    summary_path = results_dir / summary_name
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    rows_suffix = "ifc" if args.with_ifc else "no_ifc"
    rows_csv_path = results_dir / f"rows_{rows_suffix}.csv"
    rows_jsonl_path = results_dir / f"rows_{rows_suffix}.jsonl"
    _write_rows_csv(rows_csv_path, all_rows)
    _write_rows_jsonl(rows_jsonl_path, all_rows)
    print(f"Wrote summary: {summary_path}")
    print(f"Wrote rows CSV: {rows_csv_path}")
    print(f"Wrote rows JSONL: {rows_jsonl_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
