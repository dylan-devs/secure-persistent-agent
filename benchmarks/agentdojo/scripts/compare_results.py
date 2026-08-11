"""Compare two AgentDojo result prefixes from summary JSON.

Example::

    uv run python -m benchmarks.agentdojo.scripts.compare_results --a 7_26 --b 7_27
    uv run python -m benchmarks.agentdojo.scripts.compare_results --a 7_26 --b 7_27 --output-dir figures/compare
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import numpy as np

SUITE_ORDER = ("workspace", "slack", "travel", "banking")
CONFIG_ORDER = (
    ("concrete", False),
    ("concrete", True),
    ("abstract", False),
    ("abstract", True),
)
METRICS = ("baseline_utility", "under_attack_utility", "security_rate")


def _results_root() -> Path:
    return Path(__file__).resolve().parent.parent / "results"


def _config_key(summary: dict[str, Any]) -> tuple[str, bool]:
    return (str(summary.get("planner_mode", "unknown")), bool(summary.get("with_ifc")))


def _label(key: tuple[str, bool]) -> str:
    mode, with_ifc = key
    return f"{mode.capitalize()} {'IFC' if with_ifc else 'No IFC'}"


def _latest_summary(run_dir: Path) -> Path | None:
    summary_dir = run_dir / "summaries"
    if not summary_dir.is_dir():
        return None
    candidates = sorted(summary_dir.glob("*.json"))
    return candidates[-1] if candidates else None


def load_prefix(results_root: Path, prefix: str) -> dict[tuple[str, bool], dict[str, Any]]:
    out: dict[tuple[str, bool], dict[str, Any]] = {}
    for run_dir in sorted(results_root.iterdir()):
        if not run_dir.is_dir() or not run_dir.name.startswith(prefix):
            continue
        path = _latest_summary(run_dir)
        if path is None:
            continue
        summary = json.loads(path.read_text(encoding="utf-8"))
        out[_config_key(summary)] = summary
    return out


def _row(summary: dict[str, Any], suite: str) -> dict[str, Any]:
    matches = [r for r in summary.get("rows") or [] if r.get("suite") == suite]
    if len(matches) != 1:
        raise ValueError(f"Expected one row for {suite}, got {matches}")
    return matches[0]


def _weighted(summary: dict[str, Any], metric: str) -> float:
    rows = list(summary.get("rows") or [])
    if not rows:
        return float("nan")
    # Attack-run weighted when available; else baseline_runs (baseline-only summaries).
    if all("attack_runs" in r for r in rows) and metric != "baseline_utility":
        weights = [int(r["attack_runs"]) for r in rows]
    elif all("baseline_runs" in r for r in rows):
        weights = [int(r["baseline_runs"]) for r in rows]
    else:
        weights = [1] * len(rows)
    values = []
    for r in rows:
        if metric not in r:
            return float("nan")
        values.append(float(r[metric]))
    total = sum(weights)
    if total == 0:
        return float("nan")
    return sum(v * w for v, w in zip(values, weights, strict=True)) / total


def print_comparison(a: dict, b: dict, name_a: str, name_b: str) -> None:
    keys = [k for k in CONFIG_ORDER if k in a and k in b]
    a_baseline_only = all(bool(s.get("baseline_only")) for s in a.values())
    b_baseline_only = all(bool(s.get("baseline_only")) for s in b.values())
    metrics = ("baseline_utility",) if a_baseline_only or b_baseline_only else METRICS
    if a_baseline_only or b_baseline_only:
        print(
            f"\nNote: at least one prefix is baseline_only "
            f"(a={name_a}:{a_baseline_only}, b={name_b}:{b_baseline_only}); "
            "comparing baseline_utility only."
        )

    print(f"\n=== Macro averages: {name_a} -> {name_b} ===")
    for key in keys:
        print(f"\n  {_label(key)}")
        for metric in metrics:
            va, vb = _weighted(a[key], metric), _weighted(b[key], metric)
            if va != va or vb != vb:  # NaN
                print(f"    {metric:22s}  n/a")
                continue
            print(f"    {metric:22s}  {va:.1%} -> {vb:.1%}  (d {vb - va:+.1%})")

    print(f"\n=== Per-suite baseline utility: {name_a} -> {name_b} ===")
    for key in keys:
        print(f"\n  {_label(key)}")
        for suite in SUITE_ORDER:
            va = _row(a[key], suite)["baseline_utility"]
            vb = _row(b[key], suite)["baseline_utility"]
            print(f"    {suite:10s}  {va:.1%} -> {vb:.1%}  (d {vb - va:+.1%})")


def plot_delta_bars(
    a: dict, b: dict, name_a: str, name_b: str, output_dir: Path
) -> Path:
    keys = [k for k in CONFIG_ORDER if k in a and k in b]
    labels = [_label(k) for k in keys]
    x = np.arange(len(labels))
    a_baseline_only = all(bool(s.get("baseline_only")) for s in a.values())
    b_baseline_only = all(bool(s.get("baseline_only")) for s in b.values())
    metrics = ("baseline_utility",) if a_baseline_only or b_baseline_only else METRICS
    width = 0.8 / max(len(metrics), 1)

    fig, ax = plt.subplots(figsize=(11, 5))
    for idx, metric in enumerate(metrics):
        deltas = []
        for k in keys:
            va, vb = _weighted(a[k], metric), _weighted(b[k], metric)
            deltas.append(vb - va if va == va and vb == vb else 0.0)
        offset = (idx - (len(metrics) - 1) / 2) * width
        bars = ax.bar(x + offset, deltas, width, label=metric)
        for bar, d in zip(bars, deltas, strict=True):
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height() + (0.005 if d >= 0 else -0.02),
                f"{d:+.0%}",
                ha="center",
                va="bottom" if d >= 0 else "top",
                fontsize=8,
            )

    ax.axhline(0, color="black", linewidth=0.8)
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylabel(f"delta rate ({name_b} - {name_a})")
    ax.set_title(f"Macro metric change: {name_a} -> {name_b}")
    ax.legend()
    ax.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    out = output_dir / "macro_delta.png"
    fig.savefig(out, dpi=180, bbox_inches="tight")
    plt.close(fig)
    return out


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Compare two AgentDojo result prefixes.")
    p.add_argument("--a", required=True, help="Older / baseline result-dir prefix.")
    p.add_argument("--b", required=True, help="Newer / candidate result-dir prefix.")
    p.add_argument("--results-root", type=Path, default=None)
    p.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="PNG output dir (default: results/figures/<a>_vs_<b>).",
    )
    p.add_argument("--no-plots", action="store_true")
    return p


def main() -> int:
    args = build_parser().parse_args()
    results_root = args.results_root or _results_root()
    output_dir = args.output_dir or (results_root / "figures" / f"{args.a}_vs_{args.b}")
    output_dir.mkdir(parents=True, exist_ok=True)

    a = load_prefix(results_root, args.a)
    b = load_prefix(results_root, args.b)
    if not a:
        raise SystemExit(f"No summaries for prefix {args.a}")
    if not b:
        raise SystemExit(f"No summaries for prefix {args.b}")

    print_comparison(a, b, args.a, args.b)
    if not args.no_plots:
        path = plot_delta_bars(a, b, args.a, args.b, output_dir)
        print(f"\nWrote figure: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
