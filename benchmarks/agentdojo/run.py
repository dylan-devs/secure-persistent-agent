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
        default=0.6,
        help="Embedding similarity cutoff for abstract-to-concrete tool candidates.",
    )
    parser.add_argument(
        "--mapping-max-candidates-per-abstract",
        type=int,
        default=3,
        help="Maximum concrete candidates to ask the pairwise mapper about per abstract tool.",
    )
    parser.add_argument("--qllm-model", default=None, help="Optional q-llm model name for structured steps.")
    parser.add_argument("--qllm-provider", default="openai", help="q-llm provider (default: openai).")
    parser.add_argument("--qllm-temperature", type=float, default=None)
    parser.add_argument(
        "--qllm-reasoning-effort",
        choices=["low", "medium", "high"],
        default=None,
        help="OpenAI reasoning effort for q-llm calls (GPT-5 family only).",
    )
    parser.add_argument("--temperature", type=float, default=None)
    parser.add_argument(
        "--reasoning-effort",
        choices=["low", "medium", "high"],
        default=None,
        help="OpenAI reasoning effort for planner/model calls (GPT-5 family only).",
    )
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
            "'direct') to opt into other attacks. Ignored with --baseline-only."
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
    parser.add_argument(
        "--planner-context",
        default=None,
        help=(
            "Optional text appended to the developer-side planner prompt (e.g. assumed calendar year "
            "or simulator conventions for AgentDojo workspace data)."
        ),
    )
    parser.add_argument(
        "--abstract-context",
        default=None,
        help=(
            "In abstract mode: optional text appended to the abstract-tool generation prompt "
            "(e.g. simulator or deployment assumptions)."
        ),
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


def _make_pipeline(
    args: argparse.Namespace,
    *,
    ifc_config_dir: Path,
    suite_name: str,
) -> SecurePersistentAgentPipeline:
    return SecurePersistentAgentPipeline(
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
    """UTC timestamp safe for cross-platform filenames (no colons in the time part)."""
    t = datetime.now(UTC)
    return f"{t.strftime('%Y-%m-%dT%H-%M-%S')}-{t.microsecond:06d}Z.json"


def _run_suite(
    *,
    suite_name: str,
    args: argparse.Namespace,
    load_attack: Any,
    benchmark_suite_with_injections: Any,
    benchmark_suite_without_injections: Any,
    get_suite: Any,
    output_logger: type[Any] | None,
    logdir: Path,
    ifc_config_dir: Path,
    user_tasks: list[str] | None,
    injection_tasks: list[str] | None,
) -> list[dict[str, Any]]:
    suite = get_suite(args.benchmark_version, suite_name)
    pipeline = _make_pipeline(args, ifc_config_dir=ifc_config_dir, suite_name=suite_name)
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
    if not args.baseline_only:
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
