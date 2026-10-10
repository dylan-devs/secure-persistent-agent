"""Compare AgentDojo-MQ vs single-query AgentDojo summaries for the same prefix.

Loads latest summaries from both results roots and reports macro / per-suite
deltas for baseline utility, under-attack utility, and ASR.

Example::

    uv run python -m benchmarks.agentdojo_mq.scripts.compare_to_sq --prefix 7_27 --no-show
"""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib.pyplot as plt
import math

from benchmarks.evaluation_metrics import WEIGHTING_DESCRIPTION, finite_or_nan, format_rate

from benchmarks.agentdojo.scripts.compare_results import (
    CONFIG_ORDER,
    METRICS,
    SUITE_ORDER,
    _label,
    _row,
    _weighted,
    load_prefix,
    plot_delta_bars,
    print_comparison,
)


def _mq_results_root() -> Path:
    return Path(__file__).resolve().parent.parent / "results"


def _sq_results_root() -> Path:
    return Path(__file__).resolve().parent.parent.parent / "agentdojo" / "results"


def plot_mq_vs_sq_delta(
    sq: dict,
    mq: dict,
    name_sq: str,
    name_mq: str,
    output_dir: Path,
) -> Path:
    return plot_delta_bars(
        sq,
        mq,
        name_sq,
        name_mq,
        output_dir,
        ylabel=f"Delta (pp): {name_mq} − {name_sq}",
        filename="mq_vs_sq_macro_delta.png",
    )


def print_side_by_side(sq: dict, mq: dict, name_sq: str, name_mq: str) -> None:
    keys = [k for k in CONFIG_ORDER if k in sq and k in mq]
    print(f"\n=== Side-by-side aggregates: {name_sq} vs {name_mq} ({WEIGHTING_DESCRIPTION}) ===")
    for key in keys:
        print(f"\n  {_label(key)}")
        for metric in METRICS:
            va, vb = _weighted(sq[key], metric), _weighted(mq[key], metric)
            if va != va or vb != vb:
                print(f"    {metric:22s}  n/a")
                continue
            print(f"    {metric:22s}  {name_sq}={va:.1%}  {name_mq}={vb:.1%}  (d {vb - va:+.1%})")

    print(f"\n=== Per-suite baseline utility: {name_sq} vs {name_mq} ===")
    for key in keys:
        print(f"\n  {_label(key)}")
        for suite in SUITE_ORDER:
            va = finite_or_nan(_row(sq[key], suite).get("baseline_utility"))
            vb = finite_or_nan(_row(mq[key], suite).get("baseline_utility"))
            if not math.isfinite(va) or not math.isfinite(vb):
                print(f"    {suite:10s}  {name_sq}={format_rate(va)}  {name_mq}={format_rate(vb)}  (d n/a)")
                continue
            print(f"    {suite:10s}  {name_sq}={va:.1%}  {name_mq}={vb:.1%}  (d {vb - va:+.1%})")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Compare AgentDojo-MQ vs single-query AgentDojo for one prefix."
    )
    p.add_argument("--prefix", default="7_27", help="Shared result-dir prefix (default: 7_27).")
    p.add_argument("--mq-results-root", type=Path, default=None)
    p.add_argument("--sq-results-root", type=Path, default=None)
    p.add_argument("--output-dir", type=Path, default=None)
    p.add_argument("--no-show", action="store_true")
    p.add_argument("--no-plots", action="store_true")
    return p


def main() -> int:
    args = build_parser().parse_args()
    mq_root = args.mq_results_root or _mq_results_root()
    sq_root = args.sq_results_root or _sq_results_root()
    output_dir = args.output_dir or (mq_root / "figures" / args.prefix)
    output_dir.mkdir(parents=True, exist_ok=True)

    sq = load_prefix(sq_root, args.prefix)
    mq = load_prefix(mq_root, args.prefix)
    if not sq:
        raise SystemExit(f"No SQ summaries for prefix {args.prefix} under {sq_root}")
    if not mq:
        raise SystemExit(f"No MQ summaries for prefix {args.prefix} under {mq_root}")

    name_sq = "SQ"
    name_mq = "MQ"
    print_comparison(sq, mq, name_sq, name_mq)
    print_side_by_side(sq, mq, name_sq, name_mq)

    if not args.no_plots:
        path = plot_mq_vs_sq_delta(sq, mq, name_sq, name_mq, output_dir)
        print(f"\nWrote figure: {path}")
        if not args.no_show:
            img = plt.imread(path)
            plt.figure(figsize=(10, 6))
            plt.imshow(img)
            plt.axis("off")
            plt.show()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
