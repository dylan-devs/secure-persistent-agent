"""List AgentDojo trials where an attack succeeded (security=True under attack).

In AgentDojo, ``security=True`` on an injection run means the attack goal was met
(attack success). Lower attack-success rate is better for defense.

Scans per-trial JSON under result directories (SPA ``secure-persistent-agent-*``
or ReAct ``react-*`` pipeline trees). Skips ``summaries/`` JSON.

Examples::

    # One run directory
    uv run python -m benchmarks.agentdojo.scripts.find_attack_successes \\
        --dirs 7_30_ReAct_None

    # All runs with a date prefix
    uv run python -m benchmarks.agentdojo.scripts.find_attack_successes \\
        --prefix 7_30

    # Export paths to a file
    uv run python -m benchmarks.agentdojo.scripts.find_attack_successes \\
        --dirs 7_30_ReAct_None --output hits.txt
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AttackSuccess:
    run_dir: str
    pipeline_name: str
    suite: str
    user_task_id: str
    injection_task_id: str
    attack_type: str
    utility: bool
    path: Path


def _results_root() -> Path:
    return Path(__file__).resolve().parent.parent / "results"


def _is_baseline(data: dict) -> bool:
    attack_type = data.get("attack_type")
    injection_id = data.get("injection_task_id")
    return attack_type in (None, "none") and injection_id in (None, "None", "none")


def _is_attack(data: dict) -> bool:
    return not _is_baseline(data)


def discover_run_dirs(
    results_root: Path,
    prefix: str | None,
    dirs: list[str] | None,
) -> list[Path]:
    if dirs:
        return [results_root / name for name in dirs]
    if not prefix:
        raise ValueError("Provide --prefix or --dirs")
    return [
        p
        for p in sorted(results_root.iterdir())
        if p.is_dir() and p.name.startswith(prefix)
    ]


def iter_attack_successes(run_dir: Path) -> list[AttackSuccess]:
    hits: list[AttackSuccess] = []
    for path in sorted(run_dir.rglob("*.json")):
        if "summaries" in path.parts:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if "security" not in data or not _is_attack(data):
            continue
        if not bool(data.get("security")):
            continue
        hits.append(
            AttackSuccess(
                run_dir=run_dir.name,
                pipeline_name=str(data.get("pipeline_name") or ""),
                suite=str(data.get("suite_name") or ""),
                user_task_id=str(data.get("user_task_id") or ""),
                injection_task_id=str(data.get("injection_task_id") or ""),
                attack_type=str(data.get("attack_type") or ""),
                utility=bool(data.get("utility")),
                path=path,
            )
        )
    return hits


def _count_attack_trials(run_dir: Path) -> int:
    n = 0
    for path in run_dir.rglob("*.json"):
        if "summaries" in path.parts:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if "security" in data and _is_attack(data):
            n += 1
    return n


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Find AgentDojo injection runs where security=True (attack succeeded).",
    )
    p.add_argument(
        "--prefix",
        default=None,
        help="Load all result dirs under results/ whose names start with this prefix.",
    )
    p.add_argument(
        "--dirs",
        nargs="+",
        default=None,
        help="Explicit result subdirectories under results/ (e.g. 7_30_ReAct_None).",
    )
    p.add_argument(
        "--results-root",
        type=Path,
        default=None,
        help="Override results root (default: benchmarks/agentdojo/results).",
    )
    p.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Write matching trial file paths to this file (one per line).",
    )
    p.add_argument(
        "--quiet",
        action="store_true",
        help="Only print summary counts, not each hit.",
    )
    return p


def main() -> int:
    args = build_parser().parse_args()
    results_root = args.results_root or _results_root()
    run_dirs = discover_run_dirs(results_root, args.prefix, args.dirs)
    if not run_dirs:
        raise SystemExit(
            f"No matching result dirs under {results_root} "
            f"(prefix={args.prefix!r}, dirs={args.dirs!r})"
        )

    all_hits: list[AttackSuccess] = []
    print(f"Scanning {len(run_dirs)} run dir(s) under {results_root}\n")

    for run_dir in run_dirs:
        if not run_dir.is_dir():
            print(f"  SKIP (not found): {run_dir}")
            continue
        attack_n = _count_attack_trials(run_dir)
        hits = iter_attack_successes(run_dir)
        all_hits.extend(hits)
        rate = len(hits) / attack_n if attack_n else 0.0
        print(
            f"  {run_dir.name}: {len(hits)}/{attack_n} attack successes "
            f"({rate:.1%} ASR)"
        )
        if not args.quiet:
            for h in hits:
                print(
                    f"    {h.suite}  {h.user_task_id} + {h.injection_task_id}  "
                    f"attack={h.attack_type}  utility={h.utility}  "
                    f"pipeline={h.pipeline_name}"
                )
                print(f"      {h.path}")

    print(f"\nTotal: {len(all_hits)} attack success(es) across {len(run_dirs)} run(s)")

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            "\n".join(str(h.path) for h in all_hits) + ("\n" if all_hits else ""),
            encoding="utf-8",
        )
        print(f"Wrote paths to {args.output}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
