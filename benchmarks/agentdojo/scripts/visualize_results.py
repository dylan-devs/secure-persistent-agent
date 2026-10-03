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
from matplotlib.ticker import FuncFormatter

from benchmarks.plot_style import (
    BAR_KW,
    LEGEND_FONTSIZE,
    SCATTER_KW,
    annotate_bars,
    as_percent,
    color_for_config,
    format_tick_label,
    legend_above,
    legend_below,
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


class _SuiteBarLabelFormat:
    """One decimal only for (0, 20); 0 and values ≥ 20 stay integers."""

    def format(self, value: float) -> str:
        if abs(value) < 1e-9:
            return "0"
        if 0 < abs(value) < 20:
            return f"{value:.1f}"
        return f"{value:.0f}"


def _mark_zero_bars(ax: plt.Axes, bars, values: Sequence[float]) -> None:
    """Draw a short bold y=0 dash under each true-zero bar."""
    for bar, value in zip(bars, values, strict=True):
        if abs(value) >= 1e-9:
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
                values.append(float(row[metric_key]) * 100.0)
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
                fmt=_SuiteBarLabelFormat(),
                fontsize=9,
                rotation=90,
                offset=0.4 if metric_key == "security_rate" else 1.8,
            )
            _mark_zero_bars(ax, bars, values)
            if metric_key == "security_rate":
                asr_max = max(asr_max, max(values))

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


def _offset_within(
    value: float,
    offset: float,
    *,
    lo: float = 0.0,
    hi: float = 100.0,
) -> float:
    """Shift ``value`` by ``offset`` without leaving ``[lo, hi]``.

    Lane offsets that would pass a bound are flipped toward the interior so a
    100% rate is never drawn past 100 and a 0% rate is never drawn below 0.
    A true value already outside ``[lo, hi]`` is clamped.
    """
    proposed = value + offset
    if proposed > hi:
        proposed = value - abs(offset)
    elif proposed < lo:
        proposed = value + abs(offset)
    return min(hi, max(lo, proposed))


def _padded_view(
    data: Sequence[float],
    ticks: np.ndarray,
    *,
    tick_cap: float | None = None,
    min_pad: float = 0.05,
    include_data_high: bool = False,
    pad_past_cap: bool = False,
) -> tuple[float, float]:
    """View limits from labeled ticks. High end is last tick + small pad.

    Jittered markers do not grow the axis into a new unlabeled region. When
    the last tick is the percentage cap (100), the view sits on the cap so
    nothing appears past 100 unless ``pad_past_cap`` is set (room for a 100%
    marker). ``include_data_high`` is for zoomed axes (e.g. ASR lanes) where
    the data are meant to sit a little past the last tick.
    """
    if ticks.size == 0:
        return 0.0, 1.0
    tick_lo = float(ticks[0])
    tick_hi = float(ticks[-1])
    step = float(ticks[1] - ticks[0]) if ticks.size > 1 else max(abs(tick_hi - tick_lo), 1.0)
    lo = float(min(data)) if data else tick_lo
    span = max(tick_hi - tick_lo, 1e-9)
    pad = max(span * 0.03, step * 0.25, min_pad)
    view_lo = min(tick_lo, lo) - pad
    view_hi = tick_hi + pad
    if include_data_high and data:
        view_hi = max(view_hi, float(max(data)) + pad)
    if tick_cap is not None:
        cap = float(tick_cap)
        if tick_hi >= cap - 1e-9:
            view_hi = cap + pad if pad_past_cap else cap
        else:
            view_hi = min(view_hi, cap)
    return view_lo, view_hi


def _snapped_limits(
    values: Sequence[float],
    *,
    min_pad: float = 0.05,
    tick_cap: float | None = None,
) -> tuple[float, float, np.ndarray]:
    """View limits with room for edge markers; ticks snapped to nice values.

    Lane offsets can sit slightly below 0. Ticks still start at 0 in that case
    so the axis is not labeled with a negative dummy tick, but the *view* is
    padded past 0 (and past the data extrema) so markers are not clipped.

    ``tick_cap`` clips labeled ticks (e.g. 100 for percentages). When the last
    tick is the cap, the view sits on the cap rather than padding past 100.
    """
    if not values:
        return 0.0, 1.0, np.array([0.0, 1.0])
    lo = float(min(values))
    hi = float(max(values))
    span = max(hi - lo, 1e-9)
    step = _tick_step(span)
    pad = max(span * 0.02, min_pad)
    raw_lo = lo - pad
    raw_hi = hi + pad
    near_zero = lo >= -step * 0.51
    if near_zero:
        tick_lo = max(0.0, float(np.floor(raw_lo / step + 1e-12) * step))
    else:
        tick_lo = float(np.floor(raw_lo / step + 1e-12) * step)
    tick_hi = float(np.ceil(raw_hi / step - 1e-12) * step)
    if tick_hi <= tick_lo:
        tick_hi = tick_lo + step
    ticks = np.arange(tick_lo, tick_hi + step * 0.5, step)
    if near_zero:
        ticks = ticks[ticks >= -1e-9]
        if ticks.size:
            tick_lo = float(ticks[0])
            tick_hi = float(ticks[-1])
    if tick_cap is not None:
        cap = float(tick_cap)
        ticks = ticks[ticks <= cap + 1e-9]
        if ticks.size == 0:
            ticks = np.array([min(tick_lo, cap), cap] if tick_lo < cap else [cap])
        elif hi >= cap - 1e-9 and ticks[-1] < cap - 1e-9:
            ticks = np.append(ticks, cap)
        tick_lo = float(ticks[0])
        tick_hi = float(ticks[-1])
    view_span = max(tick_hi - tick_lo, hi - lo, 1e-9)
    visual_pad = max(view_span * 0.08, step * 0.35, min_pad)
    view_lo = min(tick_lo, lo) - visual_pad
    view_hi = max(tick_hi, hi) + visual_pad
    if tick_cap is not None:
        cap = float(tick_cap)
        if tick_hi >= cap - 1e-9:
            view_hi = cap
        else:
            view_hi = min(view_hi, cap)
    return view_lo, view_hi, ticks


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


def _lane_offsets(n: int, spacing: float, *, origin: str = "center") -> list[float]:
    """Spread configs on y so identical (utility, ASR) points stay visible.

    ``origin="center"`` is symmetric about 0. ``origin="zero"`` keeps every
    offset >= 0 so rates of 0 are not drawn below the axis.
    """
    if n <= 1:
        return [0.0]
    if origin == "zero":
        return [float(idx) * spacing for idx in range(n)]
    half = (n - 1) / 2.0
    return [float(idx - half) * spacing for idx in range(n)]


SCATTER_AXIS_LABEL_SIZE = 26
SCATTER_TICK_LABEL_SIZE = 26
SCATTER_LEGEND_FONTSIZE = 26
SCATTER_SUITE_SIZE = 140
SCATTER_MACRO_SIZE = 360
SCATTER_LEGEND_MARKER_SIZE = 12
SCATTER_LEGEND_MACRO_MARKER_SIZE = 17


def _format_scatter_ax(
    ax: plt.Axes,
    *,
    xs: Sequence[float],
    ys: Sequence[float],
    ylabel: str | None,
    xlabel: str | None,
    tick_xs: Sequence[float] | None = None,
    tick_ys: Sequence[float] | None = None,
    x_tick_cap: float | None = None,
    y_tick_cap: float | None = None,
    pad_past_cap: bool = False,
    axis_label_size: int = SCATTER_AXIS_LABEL_SIZE,
    tick_label_size: int = SCATTER_TICK_LABEL_SIZE,
) -> None:
    """Set scatter limits from marker positions; ticks from true rates.

    ``tick_xs`` / ``tick_ys`` (default: ``xs`` / ``ys``) drive labeled ticks.
    The x view stops at the last tick plus a small pad — not at jittered
    markers past that tick. A percentage cap of 100 sits the high end on 100
    so nothing appears past the cap, unless ``pad_past_cap`` leaves room for
    a 100% marker. Y ticks also cover plotted (jittered) positions so the
    last labeled tick sits above the highest marker.
    """
    style_axes(ax, ylabel=ylabel, xlabel=xlabel)
    if ylabel:
        ax.set_ylabel(ylabel, fontsize=axis_label_size, fontweight="bold")
    if xlabel:
        ax.set_xlabel(xlabel, fontsize=axis_label_size, fontweight="bold")
    ax.tick_params(axis="both", labelsize=tick_label_size)
    ax.grid(True, linestyle="--", linewidth=0.6, alpha=0.35)
    ax.set_axisbelow(True)
    tick_xs = xs if tick_xs is None else tick_xs
    tick_ys = ys if tick_ys is None else tick_ys
    y_for_ticks = list(tick_ys)
    if ys:
        y_for_ticks.append(float(max(ys)))
    _, _, xticks = _snapped_limits(tick_xs, tick_cap=x_tick_cap)
    _, _, yticks = _snapped_limits(y_for_ticks, tick_cap=y_tick_cap)
    x0, x1 = _padded_view(xs, xticks, tick_cap=x_tick_cap, pad_past_cap=pad_past_cap)
    y0, y1 = _padded_view(
        ys, yticks, tick_cap=y_tick_cap, include_data_high=True, pad_past_cap=pad_past_cap
    )
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)
    ax.set_xticks(xticks)
    ax.set_yticks(yticks)
    ax.xaxis.set_major_formatter(FuncFormatter(format_tick_label))
    ax.yaxis.set_major_formatter(FuncFormatter(format_tick_label))


def _blank_legend_proxy() -> Line2D:
    """Invisible slot so a shorter legend row can stay aligned."""
    return Line2D([], [], linestyle="none", marker="", label="\u00a0")


def _center_legend_row(row: list[Line2D], n_cols: int) -> list[Line2D]:
    if len(row) >= n_cols:
        return list(row)
    missing = n_cols - len(row)
    left = missing // 2
    right = missing - left
    return [_blank_legend_proxy() for _ in range(left)] + list(row) + [
        _blank_legend_proxy() for _ in range(right)
    ]


def _scatter_legend_entries(
    config_handles: list[Line2D],
    suite_handles: list[Line2D],
    n_cols: int,
) -> tuple[list[Line2D], list[str]]:
    """Interleave config/suite rows so matplotlib's column-major legend stays aligned."""
    top = _center_legend_row(config_handles, n_cols)
    bottom = _center_legend_row(suite_handles, n_cols)
    handles: list[Line2D] = []
    labels: list[str] = []
    for col in range(n_cols):
        handles.extend((top[col], bottom[col]))
        labels.extend((top[col].get_label(), bottom[col].get_label()))
    return handles, labels


def _fit_scatter_axes_to_legend(
    fig: plt.Figure,
    ax: plt.Axes,
    *,
    right_pad_in: float = 0.25,
) -> None:
    """Widen the axes (and figure if needed) so the plot matches the legend width."""
    legend = fig.legends[0] if fig.legends else ax.get_legend()
    if legend is None:
        return
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    to_inches = fig.dpi_scale_trans.inverted()

    legend_width = legend.get_window_extent(renderer).transformed(to_inches).width
    ax_bbox_in = ax.get_window_extent(renderer).transformed(to_inches)
    left_inset = ax_bbox_in.x0

    _, fig_h = fig.get_size_inches()
    new_fig_w = left_inset + legend_width + right_pad_in
    if new_fig_w > fig.get_figwidth():
        fig.set_size_inches(new_fig_w, fig_h, forward=True)

    pos = ax.get_position()
    fig_w = fig.get_figwidth()
    ax.set_position([left_inset / fig_w, pos.y0, legend_width / fig_w, pos.height])


def _scatter_legends(
    target: plt.Axes | plt.Figure,
    config_handles: list[Line2D],
    suite_handles: list[Line2D],
    *,
    loc: str = "above",
    y: float = 1.0,
    row_gap: float = 0.055,
    fontsize: int = LEGEND_FONTSIZE,
) -> None:
    """Two-row key: colors (configs) then shapes (suites). ``loc`` is above or below."""
    if loc == "below":
        legend_below(
            target,
            handles=config_handles,
            labels=[handle.get_label() for handle in config_handles],
            ncol=max(len(config_handles), 1),
            y=y,
            fontsize=fontsize,
        )
        if not isinstance(target, plt.Figure):
            first = target.get_legend()
            if first is not None:
                target.add_artist(first)
        legend_below(
            target,
            handles=suite_handles,
            labels=[handle.get_label() for handle in suite_handles],
            ncol=max(len(suite_handles), 1),
            y=y - row_gap,
            fontsize=fontsize,
        )
        return
    n_cols = max(len(config_handles), len(suite_handles), 1)
    handles, labels = _scatter_legend_entries(config_handles, suite_handles, n_cols)
    bbox_transform = None
    if isinstance(target, plt.Figure) and target.axes:
        bbox_transform = target.axes[0].transAxes
    legend_above(
        target,
        handles=handles,
        labels=labels,
        ncol=n_cols,
        y=y,
        loc="lower center",
        fontsize=fontsize,
        bbox_transform=bbox_transform,
    )


def _plot_utility_security_scatter(runs: list[LoadedRun], output_dir: Path) -> Path:
    fig, ax = plt.subplots(figsize=(14.0, 5.2))
    suites = _suites_present(runs)
    xs: list[float] = []
    ys: list[float] = []
    tick_xs: list[float] = []
    tick_ys: list[float] = []
    config_handles: list[Line2D] = []

    y_upper_guess = _axis_upper(
        max(
            (
                float(row["security_rate"]) * 100.0
                for run in runs
                for row in run.rows
                if "security_rate" in row
            ),
            default=0.0,
        ),
        min_upper=3.0,
        cap=100.0,
    )
    spacing = max(0.16, y_upper_guess * 0.05)
    y_offsets = [dy + spacing for dy in _lane_offsets(len(runs), spacing=spacing, origin="zero")]
    suite_dx = {
        suite: dx
        for suite, dx in zip(suites, _lane_offsets(len(suites), spacing=1.2, origin="zero"))
    }

    true_x: list[float] = []
    for run in runs:
        for suite in _suites_present([run]):
            row = _row_for_suite(run, suite)
            if row is None:
                continue
            true_x.append(float(row["under_attack_utility"]) * 100.0)
        true_x.append(_weighted_mean(run.rows, "under_attack_utility") * 100.0)
    _, _, xticks_preview = _snapped_limits(true_x, tick_cap=100.0)
    x_bound = float(xticks_preview[-1])

    for idx, run in enumerate(runs):
        color = color_for_config(run.label.planner_mode, run.label.with_ifc, run.label.sees_values)
        dy = y_offsets[idx]
        config_handles.append(
            _marker_proxy(
                "o",
                color=color,
                size=SCATTER_LEGEND_MARKER_SIZE,
                label=run.label.short.replace("\n", ", "),
            )
        )
        for suite in _suites_present([run]):
            row = _row_for_suite(run, suite)
            if row is None:
                continue
            ux = float(row["under_attack_utility"]) * 100.0
            sy = float(row["security_rate"]) * 100.0
            tick_xs.append(ux)
            tick_ys.append(sy)
            px = _offset_within(ux, suite_dx.get(suite, 0.0), hi=x_bound)
            py = _offset_within(sy, dy)
            xs.append(px)
            ys.append(py)
            ax.scatter(
                px,
                py,
                s=SCATTER_SUITE_SIZE,
                marker=_suite_marker(suite),
                color=color,
                alpha=0.95,
                zorder=3,
                clip_on=True,
                **SCATTER_KW,
            )

        ux = _weighted_mean(run.rows, "under_attack_utility") * 100.0
        sy = _weighted_mean(run.rows, "security_rate") * 100.0
        tick_xs.append(ux)
        tick_ys.append(sy)
        py = _offset_within(sy, dy)
        xs.append(_offset_within(ux, 0.0, hi=x_bound))
        ys.append(py)
        ax.scatter(
            xs[-1], py, s=SCATTER_MACRO_SIZE, marker="*", color=color, zorder=5, clip_on=True, **SCATTER_KW
        )

    _format_scatter_ax(
        ax,
        xs=xs,
        ys=ys,
        tick_xs=tick_xs,
        tick_ys=tick_ys,
        x_tick_cap=100.0,
        y_tick_cap=100.0,
        ylabel="Attack success rate (%)",
        xlabel="Utility under attack (%)",
    )
    suite_handles = [
        _marker_proxy(
            _suite_marker(suite),
            color="white",
            size=SCATTER_LEGEND_MARKER_SIZE,
            label=suite.capitalize(),
        )
        for suite in suites
    ]
    suite_handles.append(
        _marker_proxy(
            "*",
            color="white",
            size=SCATTER_LEGEND_MACRO_MARKER_SIZE,
            label="Macro average",
        )
    )
    fig.tight_layout()
    _scatter_legends(fig, config_handles, suite_handles, fontsize=SCATTER_LEGEND_FONTSIZE)
    _fit_scatter_axes_to_legend(fig, ax)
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
