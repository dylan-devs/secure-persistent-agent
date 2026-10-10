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
from matplotlib.lines import Line2D

from benchmarks.evaluation_metrics import (
    WEIGHTING_DESCRIPTION,
    finite_or_nan,
    format_rate,
    weighted_metric,
)

from benchmarks.evaluation_scatter import ScatterConfig, ScatterPoint, config_code, draw_scatter

from benchmarks.plot_style import (
    BAR_KW,
    LEGEND_FONTSIZE,
    annotate_bars,
    as_percent,
    color_for_config,
    legend_above,
    save_figure,
    style_axes,
)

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
    return weighted_metric(rows, metric)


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


def _mark_zero_bars(ax: plt.Axes, bars, values: Sequence[float]) -> None:
    """Draw a short bold y=0 dash under each true-zero bar."""
    for bar, value in zip(bars, values, strict=True):
        if not np.isfinite(value) or abs(value) >= 1e-9:
            continue
        x0 = bar.get_x()
        ax.plot(
            [x0, x0 + bar.get_width()],
            [0.0, 0.0],
            color="black",
            linewidth=1.2,
            solid_capstyle="butt",
            zorder=5,
            clip_on=False,
        )


def _mark_unavailable_bars(ax: plt.Axes, bars, values: Sequence[float]) -> None:
    """Label undefined measurements instead of drawing a zero-valued bar."""
    for bar, value in zip(bars, values, strict=True):
        if np.isfinite(value):
            continue
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            0.02,
            "n/a",
            transform=ax.get_xaxis_transform(),
            ha="center",
            va="bottom",
            fontsize=8,
            rotation=90,
        )


def _plot_suite_bars(runs: list[LoadedRun], output_dir: Path) -> Path:
    suites = _suites_present(runs)
    n_configs = len(runs)
    n_metrics = len(METRICS)
    x = np.arange(len(suites))
    width = 0.8 / n_configs

    fig, axes = plt.subplots(
        1,
        n_metrics,
        figsize=(16.5 if n_configs > 4 else 15.0, 4.6),
        sharey=False,
    )
    if n_metrics == 1:
        axes = [axes]

    for ax, (metric_key, metric_title) in zip(axes, METRICS, strict=True):
        asr_max = 0.0
        for idx, run in enumerate(runs):
            offset = (idx - (n_configs - 1) / 2) * width
            positions: list[float] = []
            values: list[float] = []
            for j, suite in enumerate(suites):
                row = _row_for_suite(run, suite)
                if row is None:
                    continue
                positions.append(float(x[j] + offset))
                values.append(finite_or_nan(row.get(metric_key)) * 100.0)
            if not positions:
                continue
            bars = ax.bar(
                positions,
                values,
                width,
                label=run.label.short,
                color=color_for_config(
                    run.label.planner_mode,
                    run.label.with_ifc,
                    run.label.sees_values,
                ),
                **BAR_KW,
            )
            annotate_bars(
                ax,
                bars,
                values,
                fontsize=9,
                rotation=90,
                offset=0.4 if metric_key == "security_rate" else 1.8,
            )
            _mark_zero_bars(ax, bars, values)
            _mark_unavailable_bars(ax, bars, values)
            if metric_key == "security_rate":
                asr_max = max(asr_max, max((v for v in values if np.isfinite(v)), default=0.0))

        ax.set_title(metric_title, fontsize=15, fontweight="bold", pad=10)
        ax.set_xticks(x)
        ax.set_xticklabels([s.capitalize() for s in suites], fontweight="bold")
        style_axes(ax, ylabel="Rate (%)", percent=True)
        ax.set_xlabel("Suite", fontsize=16, fontweight="bold")
        if metric_key == "security_rate":
            # Values are already percent; 0–20 matches a 0–0.2 rate scale.
            upper = _axis_upper(asr_max, min_upper=20.0, cap=100.0)
            ax.set_ylim(0, upper * 1.12)
            step = _tick_step(upper)
            ax.set_yticks(np.arange(0.0, upper + step * 0.5, step))
            for label in ax.get_yticklabels():
                label.set_fontweight("bold")

    handles, labels = axes[0].get_legend_handles_labels()
    labels = [" ".join(label.split()) for label in labels]
    legend_above(fig, handles=handles, labels=labels, ncol=n_configs, y=1.08, fontsize=LEGEND_FONTSIZE)
    return save_figure(fig, output_dir / "by_suite.png")


def _plot_macro_bars(runs: list[LoadedRun], output_dir: Path) -> Path:
    labels = [run.label.short for run in runs]
    x = np.arange(len(labels))
    width = 0.23
    series_colors = ("#E69F00", "#56B4E9", "#009E73")

    fig, ax = plt.subplots(figsize=(11.2 if len(runs) > 4 else 10.5, 4.4))
    for idx, (metric_key, metric_title) in enumerate(METRICS):
        values = as_percent([_weighted_mean(run.rows, metric_key) for run in runs])
        offset = (idx - 1) * width
        bars = ax.bar(
            x + offset,
            values,
            width,
            label=metric_title.replace("\n", " "),
            color=series_colors[idx],
            **BAR_KW,
        )
        annotate_bars(ax, bars, values, fmt="{:.1f}", fontsize=11, offset=1.4)
        _mark_zero_bars(ax, bars, values)
        _mark_unavailable_bars(ax, bars, values)

    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontweight="bold")
    style_axes(ax, ylabel="Rate (%)", xlabel="Configuration", percent=True)
    legend_above(ax, ncol=3, fontsize=LEGEND_FONTSIZE, y=1.18)
    return save_figure(fig, output_dir / "macro_average.png")


SUITE_MARKERS: dict[str, str] = {
    "workspace": "o",
    "slack": "s",
    "travel": "^",
    "banking": "D",
}
_EXTRA_SUITE_MARKERS = ("v", "P", "X", "h")


def _tick_step(span: float) -> float:
    """Major-tick spacing for a zoomed percentage axis."""
    if span <= 4:
        return 0.5
    if span <= 8:
        return 1.0
    if span <= 16:
        return 2.0
    if span <= 40:
        return 5.0
    if span <= 80:
        return 10.0
    return 20.0


def _axis_upper(max_value: float, *, min_upper: float, cap: float | None = None) -> float:
    """Round an axis ceiling up to a readable tick, with a minimum span."""
    target = max(float(max_value) * 1.12, float(max_value) + 0.8, float(min_upper))
    if cap is not None:
        target = min(target, cap)
    step = _tick_step(target)
    upper = float(np.ceil(target / step - 1e-12) * step)
    if cap is not None:
        upper = min(upper, cap)
        if upper < max_value:
            upper = cap
    return upper


def _marker_proxy(marker: str, *, color: str, size: float, label: str) -> Line2D:
    return Line2D(
        [0],
        [0],
        linestyle="none",
        marker=marker,
        markersize=size,
        markerfacecolor=color,
        markeredgecolor="black",
        markeredgewidth=0.5,
        label=label,
    )


def _suite_marker(suite: str) -> str:
    if suite in SUITE_MARKERS:
        return SUITE_MARKERS[suite]
    used = set(SUITE_MARKERS.values())
    extras = [marker for marker in _EXTRA_SUITE_MARKERS if marker not in used]
    if not extras:
        extras = list(_EXTRA_SUITE_MARKERS)
    return extras[sum(ord(ch) for ch in suite) % len(extras)]


def utility_security_points(runs: list[LoadedRun]) -> tuple[list[ScatterPoint], list[ScatterConfig]]:
    """Percent coordinates, without rounding, jitter, clamping, or offsets."""
    points: list[ScatterPoint] = []
    configs: list[ScatterConfig] = []
    for run in runs:
        config = ScatterConfig(
            config_code(run.label.planner_mode, run.label.with_ifc, run.label.sees_values),
            run.label.short.replace("\n", " "),
            color_for_config(run.label.planner_mode, run.label.with_ifc, run.label.sees_values),
        )
        configs.append(config)
        for suite in _suites_present([run]):
            row = _row_for_suite(run, suite)
            points.append(ScatterPoint(
                config, suite,
                finite_or_nan(row.get("under_attack_utility")) * 100.0,
                finite_or_nan(row.get("security_rate")) * 100.0,
                _suite_marker(suite),
            ))
        points.append(ScatterPoint(
            config, "aggregate",
            _weighted_mean(run.rows, "under_attack_utility") * 100.0,
            _weighted_mean(run.rows, "security_rate") * 100.0, "*",
        ))
    return points, configs


def _plot_utility_security_scatter(runs: list[LoadedRun], output_dir: Path) -> Path:
    points, configs = utility_security_points(runs)
    fig, _ = draw_scatter(
        points, configs, xlabel="Utility under attack (%)", ylabel="Attack success rate (%)",
    )
    return save_figure(fig, output_dir / "utility_security.png", tight=False)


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
                f"  {suite:10s}  baseline={format_rate(row.get('baseline_utility'))}  "
                f"under_attack={format_rate(row.get('under_attack_utility'))}  "
                f"attack_success={format_rate(row.get('security_rate'))}  "
                f"(baseline_n={row.get('baseline_runs', 'n/a')}, attack_n={row.get('attack_runs', 'n/a')})"
            )

    print(f"\nAggregates ({WEIGHTING_DESCRIPTION})\n" + "=" * 72)
    for entry in _macro_table(runs):
        config = entry.pop("config")
        model = entry.pop("model")
        attack = entry.pop("attack")
        parts = "  ".join(f"{k}={format_rate(v)}" for k, v in entry.items())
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
        help="Directory for PNG/PDF output (default: <results-root>/figures/<prefix-or-custom>).",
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
