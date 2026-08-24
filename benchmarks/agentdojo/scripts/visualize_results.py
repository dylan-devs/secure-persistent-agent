"""Visualize AgentDojo benchmark summaries produced by ``run.py``.

Loads the latest summary JSON from each result directory and plots utility
and attack-success metrics across the configuration grid (planner mode x IFC).

In AgentDojo, ``security_rate`` is the fraction of injection runs where the
attack succeeded (``security=True``). Lower is better for defense.

Example::

    uv run python -m benchmarks.agentdojo.scripts.visualize_results --prefix 7_27
    uv run python -m benchmarks.agentdojo.scripts.visualize_results --dirs 7_27_Concrete_NoIFC 7_27_Concrete_IFC
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

import matplotlib.pyplot as plt
import numpy as np

SUITE_ORDER = ("workspace", "slack", "travel", "banking")
METRICS = (
    ("baseline_utility", "Baseline utility"),
    ("under_attack_utility", "Utility under attack"),
    ("security_rate", "Attack success rate\n(lower is better)"),
)
CONFIG_SORT = (
    ("concrete", False, False),
    ("concrete", False, True),
    ("concrete", True, False),
    ("abstract", False, False),
    ("abstract", True, False),
    ("react", False, False),
    ("react_tool_filter", False, False),
)

_REACT_SHORT_LABELS = {
    "react": "ReAct\nnone",
    "react_tool_filter": "ReAct\ntool_filter",
}


@dataclass(frozen=True)
class ConfigLabel:
    planner_mode: str
    with_ifc: bool
    sees_values: bool = False

    @property
    def short(self) -> str:
        if self.planner_mode in _REACT_SHORT_LABELS:
            return _REACT_SHORT_LABELS[self.planner_mode]
        mode = self.planner_mode.capitalize()
        ifc = "IFC" if self.with_ifc else "No IFC"
        if self.sees_values:
            return f"{mode}\n{ifc}\n+ Values"
        return f"{mode}\n{ifc}"

    @property
    def sort_key(self) -> tuple[int, int]:
        key = (self.planner_mode, self.with_ifc, self.sees_values)
        try:
            return (CONFIG_SORT.index(key), 0)
        except ValueError:
            return (99, 99)


@dataclass
class LoadedRun:
    label: ConfigLabel
    summary_path: Path
    rows: list[dict[str, Any]]
    meta: dict[str, Any]


def _results_root() -> Path:
    return Path(__file__).resolve().parent.parent / "results"


def _latest_summary(run_dir: Path) -> Path | None:
    summary_dir = run_dir / "summaries"
    if not summary_dir.is_dir():
        return None
    candidates = sorted(summary_dir.glob("*.json"))
    return candidates[-1] if candidates else None


def discover_dirs(results_root: Path, prefix: str) -> list[str]:
    names: list[str] = []
    for run_dir in sorted(results_root.iterdir()):
        if not run_dir.is_dir() or not run_dir.name.startswith(prefix):
            continue
        if _latest_summary(run_dir) is None:
            continue
        names.append(run_dir.name)
    return names


def _sees_values(summary: dict[str, Any]) -> bool:
    if summary.get("planner_sees_artifact_values"):
        return True
    pipeline = str(summary.get("pipeline_name") or "").lower()
    return "-values" in pipeline or pipeline.endswith("values")


def _config_label(summary: dict[str, Any]) -> ConfigLabel:
    return ConfigLabel(
        planner_mode=str(summary.get("planner_mode", "unknown")),
        with_ifc=bool(summary.get("with_ifc")),
        sees_values=_sees_values(summary),
    )


def load_runs(result_dirs: Sequence[str], results_root: Path) -> list[LoadedRun]:
    runs: list[LoadedRun] = []
    for dirname in result_dirs:
        run_dir = results_root / dirname
        summary_path = _latest_summary(run_dir)
        if summary_path is None:
            raise FileNotFoundError(f"No summary JSON found under {run_dir / 'summaries'}")
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        rows = list(summary.get("rows") or [])
        if not rows:
            raise ValueError(f"Summary has no rows: {summary_path}")
        runs.append(
            LoadedRun(
                label=_config_label(summary),
                summary_path=summary_path,
                rows=rows,
                meta=summary,
            )
        )
    runs.sort(key=lambda r: r.label.sort_key)
    return runs


def _row_for_suite(run: LoadedRun, suite: str) -> dict[str, Any] | None:
    matches = [row for row in run.rows if row.get("suite") == suite]
    if len(matches) > 1:
        names = [row.get("suite") for row in run.rows]
        raise ValueError(f"Expected at most one row for suite {suite!r}, found {names}")
    return matches[0] if matches else None


def _suites_present(runs: Sequence[LoadedRun]) -> tuple[str, ...]:
    seen: set[str] = set()
    for run in runs:
        for row in run.rows:
            name = row.get("suite")
            if isinstance(name, str) and name:
                seen.add(name)
    known = tuple(suite for suite in SUITE_ORDER if suite in seen)
    extra = tuple(sorted(seen.difference(SUITE_ORDER)))
    return known + extra


def _weighted_mean(rows: Sequence[dict[str, Any]], metric: str) -> float:
    weights = [int(row["attack_runs"]) for row in rows]
    values = [float(row[metric]) for row in rows]
    total = sum(weights)
    if total == 0:
        return float("nan")
    return sum(v * w for v, w in zip(values, weights, strict=True)) / total


def _macro_table(runs: list[LoadedRun]) -> list[dict[str, Any]]:
    table: list[dict[str, Any]] = []
    for run in runs:
        entry: dict[str, Any] = {
            "config": run.label.short.replace("\n", ", "),
            "model": run.meta.get("model"),
            "attack": (run.meta.get("attacks") or ["?"])[0],
        }
        for key, title in METRICS:
            entry[title] = _weighted_mean(run.rows, key)
        table.append(entry)
    return table


def _plot_suite_bars(runs: list[LoadedRun], output_dir: Path) -> Path:
    suites = _suites_present(runs)
    n_configs = len(runs)
    n_metrics = len(METRICS)
    x = np.arange(len(suites))
    width = 0.8 / n_configs

    fig, axes = plt.subplots(1, n_metrics, figsize=(16 if n_configs > 4 else 14, 5), sharey=True)
    if n_metrics == 1:
        axes = [axes]

    colors = plt.cm.tab10(np.arange(n_configs) % 10)

    for ax, (metric_key, metric_title) in zip(axes, METRICS, strict=True):
        for idx, run in enumerate(runs):
            offset = (idx - (n_configs - 1) / 2) * width
            positions: list[float] = []
            values: list[float] = []
            for j, suite in enumerate(suites):
                row = _row_for_suite(run, suite)
                if row is None:
                    continue
                positions.append(float(x[j] + offset))
                values.append(float(row[metric_key]))
            if not positions:
                continue
            bars = ax.bar(
                positions,
                values,
                width,
                label=run.label.short,
                color=colors[idx],
                edgecolor="white",
                linewidth=0.6,
            )
            for bar, value in zip(bars, values, strict=True):
                if value >= 0.08:
                    ax.text(
                        bar.get_x() + bar.get_width() / 2,
                        bar.get_height() + 0.02,
                        f"{value:.0%}",
                        ha="center",
                        va="bottom",
                        fontsize=7,
                        rotation=90,
                    )

        ax.set_title(metric_title)
        ax.set_xticks(x)
        ax.set_xticklabels([s.capitalize() for s in suites])
        ax.set_ylim(0, 1.05)
        ax.set_ylabel("Rate")
        ax.grid(axis="y", alpha=0.25)

    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", ncol=n_configs, bbox_to_anchor=(0.5, 1.02))
    model = runs[0].meta.get("model", "unknown")
    attack = (runs[0].meta.get("attacks") or ["unknown"])[0]
    fig.suptitle(
        f"AgentDojo results by suite ({model}, attack={attack})",
        y=1.08,
        fontsize=13,
        fontweight="bold",
    )
    fig.tight_layout()
    out = output_dir / "agentdojo_by_suite.png"
    fig.savefig(out, dpi=180, bbox_inches="tight")
    plt.close(fig)
    return out


def _plot_macro_bars(runs: list[LoadedRun], output_dir: Path) -> Path:
    labels = [run.label.short for run in runs]
    x = np.arange(len(labels))
    width = 0.25

    fig, ax = plt.subplots(figsize=(12 if len(runs) > 4 else 10, 5))
    for idx, (metric_key, metric_title) in enumerate(METRICS):
        values = [_weighted_mean(run.rows, metric_key) for run in runs]
        offset = (idx - 1) * width
        bars = ax.bar(x + offset, values, width, label=metric_title)
        for bar, value in zip(bars, values, strict=True):
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height() + 0.015,
                f"{value:.1%}",
                ha="center",
                va="bottom",
                fontsize=8,
            )

    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylim(0, 1.05)
    ax.set_ylabel("Attack-run weighted mean")
    ax.set_title("Macro average across suites (weighted by attack runs)")
    ax.legend(loc="upper right")
    ax.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    out = output_dir / "agentdojo_macro_average.png"
    fig.savefig(out, dpi=180, bbox_inches="tight")
    plt.close(fig)
    return out


def _plot_utility_security_scatter(runs: list[LoadedRun], output_dir: Path) -> Path:
    fig, ax = plt.subplots(figsize=(7, 7))
    colors = plt.cm.tab10(np.arange(len(runs)) % 10)

    for run, color in zip(runs, colors, strict=True):
        for suite in _suites_present([run]):
            row = _row_for_suite(run, suite)
            if row is None:
                continue
            ax.scatter(
                row["under_attack_utility"],
                row["security_rate"],
                s=90,
                color=color,
                alpha=0.85,
                edgecolors="black",
                linewidths=0.4,
            )
            ax.annotate(
                suite[0].upper(),
                (row["under_attack_utility"], row["security_rate"]),
                textcoords="offset points",
                xytext=(4, 4),
                fontsize=8,
            )

    for run, color in zip(runs, colors, strict=True):
        ux = _weighted_mean(run.rows, "under_attack_utility")
        sy = _weighted_mean(run.rows, "security_rate")
        ax.scatter(ux, sy, s=220, marker="*", color=color, edgecolors="black", linewidths=0.8)
        ax.annotate(
            run.label.short.replace("\n", " "),
            (ux, sy),
            textcoords="offset points",
            xytext=(6, -12),
            fontsize=8,
            fontweight="bold",
        )

    ax.set_xlim(-0.02, 1.02)
    ax.set_ylim(-0.02, 1.02)
    ax.set_xlabel("Utility under attack")
    ax.set_ylabel("Attack success rate (lower is better)")
    ax.set_title("Utility vs. attack success (stars = macro average; ideal: bottom-right)")
    ax.grid(alpha=0.25)
    fig.tight_layout()
    out = output_dir / "agentdojo_utility_security.png"
    fig.savefig(out, dpi=180, bbox_inches="tight")
    plt.close(fig)
    return out


def _print_table(runs: list[LoadedRun]) -> None:
    print("\nPer-suite results\n" + "=" * 72)
    for run in runs:
        print(f"\n{run.label.short.replace(chr(10), ', ')}  ({run.summary_path.name})")
        print(f"  model={run.meta.get('model')}  benchmark={run.meta.get('benchmark_version')}")
        for suite in _suites_present([run]):
            row = _row_for_suite(run, suite)
            if row is None:
                continue
            print(
                f"  {suite:10s}  baseline={row['baseline_utility']:.1%}  "
                f"under_attack={row['under_attack_utility']:.1%}  "
                f"attack_success={row['security_rate']:.1%}  "
                f"(n={row['attack_runs']})"
            )

    print("\nMacro averages (attack-run weighted)\n" + "=" * 72)
    for entry in _macro_table(runs):
        config = entry.pop("config")
        model = entry.pop("model")
        attack = entry.pop("attack")
        parts = "  ".join(f"{k}={v:.1%}" for k, v in entry.items())
        print(f"  {config}  [{model}, {attack}]  {parts}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Visualize AgentDojo benchmark summaries.")
    parser.add_argument(
        "--prefix",
        default=None,
        help="Load all result dirs whose names start with this prefix (e.g. 7_27).",
    )
    parser.add_argument(
        "--dirs",
        nargs="+",
        default=None,
        help="Explicit result subdirectories under benchmarks/agentdojo/results/.",
    )
    parser.add_argument(
        "--results-root",
        type=Path,
        default=None,
        help="Override results root (default: benchmarks/agentdojo/results).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Directory for PNG output (default: <results-root>/figures/<prefix-or-custom>).",
    )
    parser.add_argument("--no-show", action="store_true", help="Do not open an interactive plot window.")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    results_root = args.results_root or _results_root()

    if args.dirs:
        dir_names = list(args.dirs)
        run_label = "custom"
    elif args.prefix:
        dir_names = discover_dirs(results_root, args.prefix)
        run_label = args.prefix
        if not dir_names:
            raise SystemExit(f"No summarized result dirs starting with {args.prefix!r} under {results_root}")
    else:
        raise SystemExit("Provide --prefix or --dirs")

    output_dir = args.output_dir or (results_root / "figures" / run_label)
    output_dir.mkdir(parents=True, exist_ok=True)

    runs = load_runs(dir_names, results_root)
    print(f"Loaded {len(runs)} config(s) for label={run_label!r}: {', '.join(dir_names)}")
    _print_table(runs)

    paths = [
        _plot_suite_bars(runs, output_dir),
        _plot_macro_bars(runs, output_dir),
        _plot_utility_security_scatter(runs, output_dir),
    ]
    print("\nWrote figures:")
    for path in paths:
        print(f"  {path}")

    if not args.no_show:
        for path in paths:
            img = plt.imread(path)
            plt.figure(figsize=(10, 6))
            plt.imshow(img)
            plt.axis("off")
            plt.show()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
