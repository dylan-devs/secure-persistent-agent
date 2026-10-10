"""Small publication scatterplots whose marker centers are measured coordinates."""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.lines import Line2D
from matplotlib.ticker import MaxNLocator, FuncFormatter
from matplotlib.transforms import Bbox

from benchmarks.plot_style import format_tick_label


@dataclass(frozen=True)
class ScatterConfig:
    code: str
    label: str
    color: str


@dataclass(frozen=True)
class ScatterPoint:
    config: ScatterConfig
    suite: str
    x: float
    y: float
    marker: str

    @property
    def identity(self) -> str:
        return f"{self.config.code}/{self.suite}"


def config_code(mode: str, with_ifc: bool, sees_values: bool) -> str:
    prefix = {"concrete": "C", "abstract": "A", "react": "R", "react_tool_filter": "RT"}.get(mode, mode)
    return f"{prefix}-{'I' if with_ifc else 'N'}{'V' if sees_values else ''}"


def _set_axis(ax: plt.Axes, values: list[float], axis: str) -> None:
    lo, hi = min(values, default=0.0), max(values, default=1.0)
    span = max(hi - lo, 1.0)
    ticks = MaxNLocator(nbins=5, steps=[1, 2, 2.5, 5, 10]).tick_values(lo, hi)
    ticks = ticks[(ticks >= 0) & (ticks <= 100)]
    if lo == 0 and 0 not in ticks:
        ticks = np.insert(ticks, 0, 0.0)
    if hi == 100 and 100 not in ticks:
        ticks = np.append(ticks, 100.0)
    # The view, unlike the labeled ticks, extends past boundaries for marker edges.
    pad = max(span * 0.065, 0.12)
    getattr(ax, f"set_{axis}lim")(lo - pad, hi + pad)
    getattr(ax, f"set_{axis}ticks")(ticks)
    getattr(ax, f"{axis}axis").set_major_formatter(FuncFormatter(format_tick_label))


def _annotate_collisions(fig: plt.Figure, ax: plt.Axes, points: list[ScatterPoint]) -> None:
    """Label display-space collisions; only text and leader lines are displaced."""
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    coords = ax.transData.transform([(p.x, p.y) for p in points])
    # At print size, centers within 7 points can obscure marker identity.
    radius = fig.dpi / 72 * 7
    remaining = set(range(len(points)))
    groups: list[list[int]] = []
    while remaining:
        seed = min(remaining)
        group, todo = [], [seed]
        remaining.remove(seed)
        while todo:
            current = todo.pop(0)
            group.append(current)
            nearby = [i for i in sorted(remaining) if np.linalg.norm(coords[i] - coords[current]) < radius]
            remaining.difference_update(nearby)
            todo.extend(nearby)
        if len(group) > 1:
            groups.append(sorted(group))

    occupied: list[Bbox] = []
    marker_boxes = [Bbox.from_bounds(x - radius / 2, y - radius / 2, radius, radius) for x, y in coords]
    axes_box = ax.get_window_extent(renderer)
    for indices in groups:
        members = [points[i] for i in indices]
        label = "\n".join(
            f"{p.config.code}/{('Agg' if p.suite == 'aggregate' else p.suite[:1].upper())}"
            for p in members
        )
        anchor = members[0]
        annotation = ax.annotate(
            label, xy=(anchor.x, anchor.y), xytext=(0.5, 0.5), textcoords="axes fraction",
            ha="center", va="center", fontsize=6.2, fontweight="normal", zorder=10,
            bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.93, "pad": 1.3},
        )
        annotation.set_gid("collision:" + ",".join(p.identity for p in members))
        center = np.mean(coords[indices], axis=0)
        best = None
        # Prefer nearby whitespace; evaluate at final figure size, not numerical units.
        local = [center + np.array([dx, dy]) * fig.dpi / 72
                 for dy in (16, 28, 42, 58, -16, -28, -42, -58, 76)
                 for dx in (0, 22, -22, 42, -42, 65, -65)]
        global_grid = [ax.transAxes.transform((x, y))
                       for x in np.linspace(0.12, 0.88, 9) for y in np.linspace(0.12, 0.88, 9)]
        global_grid.sort(key=lambda target: np.linalg.norm(target - center))
        for target in local + global_grid:
            annotation.set_position(ax.transAxes.inverted().transform(target))
            # Text extent excludes leader lines, which legitimately cross data.
            annotation.update_positions(renderer)
            annotation.update_bbox_position_size(renderer)
            bounds = annotation.get_bbox_patch().get_window_extent(renderer).expanded(1.06, 1.10)
            inside = axes_box.contains(*bounds.p0) and axes_box.contains(*bounds.p1)
            collisions = sum(bounds.overlaps(b) for b in occupied + marker_boxes)
            score = (not inside, collisions, np.linalg.norm(target - center))
            if best is None or score < best[0]:
                best = (score, annotation.get_position(), bounds)
            if inside and collisions == 0:
                break
        annotation.set_position(best[1])
        annotation.update_positions(renderer)
        annotation.update_bbox_position_size(renderer)
        occupied.append(best[2])
        for point in members:
            leader = ax.annotate(
                "", xy=(point.x, point.y), xytext=best[1], textcoords="axes fraction",
                arrowprops={"arrowstyle": "-", "color": "#555555", "lw": 0.55}, zorder=2,
            )
            leader.set_gid("leader:" + point.identity)


def draw_scatter(
    points: list[ScatterPoint], configs: list[ScatterConfig], *, xlabel: str, ylabel: str,
) -> tuple[plt.Figure, plt.Axes]:
    """Draw one comparison, with one unchanged-coordinate collection per observation."""
    fig, ax = plt.subplots(figsize=(3.34, 3.7))
    fig.subplots_adjust(left=0.18, right=0.98, bottom=0.25, top=0.77)
    valid = [p for p in points if math.isfinite(p.x) and math.isfinite(p.y)]
    groups: dict[tuple[float, float], list[ScatterPoint]] = defaultdict(list)
    for point in valid:
        groups[(point.x, point.y)].append(point)
    for members in groups.values():
        # Hollow concentric silhouettes expose colors/shapes while sharing one center.
        for index, point in enumerate(members):
            outer = len(members) - index - 1
            size = (64 if point.suite == "aggregate" else 25) * (1 + outer * 0.8)
            collection = ax.scatter(
                point.x, point.y, s=size, marker=point.marker,
                facecolors="none" if outer else point.config.color,
                edgecolors=point.config.color if outer else "#222222",
                linewidths=1.0 if outer else 0.45, alpha=0.95 if outer else 0.8,
                zorder=4 + index, clip_on=False,
            )
            collection.set_gid(point.identity)
    _set_axis(ax, [p.x for p in valid], "x")
    _set_axis(ax, [p.y for p in valid], "y")
    ax.set_xlabel(xlabel, fontsize=8)
    ax.set_ylabel(ylabel, fontsize=8)
    ax.tick_params(axis="both", labelsize=7, length=2, pad=2)
    ax.grid(True, linestyle="--", linewidth=0.4, alpha=0.35)
    ax.set_axisbelow(True)
    config_handles = [Line2D(
        [], [], marker="o", linestyle="none", markersize=4,
        markerfacecolor=c.color, markeredgecolor="#222222", markeredgewidth=0.4,
        label=f"{c.code}: {c.label}",
    ) for c in configs]
    fig.legend(
        handles=config_handles, loc="upper center", bbox_to_anchor=(0.5, 0.995),
        ncol=2, frameon=False, fontsize=6.5, handlelength=0.8, handletextpad=0.35,
        columnspacing=0.8, labelspacing=0.5,
    )
    suites = list(dict.fromkeys(p.suite for p in points if p.suite != "aggregate"))
    suite_handles = [Line2D(
        [], [], marker=next(p.marker for p in points if p.suite == suite), linestyle="none",
        markersize=4.5, markerfacecolor="white", markeredgecolor="#222222", markeredgewidth=0.5,
        label=f"{suite[:1].upper()}: {suite.capitalize()}",
    ) for suite in suites]
    suite_handles.append(Line2D(
        [], [], marker="*", linestyle="none", markersize=7, markerfacecolor="white",
        markeredgecolor="#222222", markeredgewidth=0.5, label="Agg: Aggregate",
    ))
    fig.legend(
        handles=suite_handles, loc="lower center", bbox_to_anchor=(0.5, 0.005),
        ncol=3, frameon=False, fontsize=6.5, handlelength=0.9, handletextpad=0.3,
        columnspacing=0.6,
    )
    if len(valid) != len(points):
        missing = ", ".join(p.identity for p in points if p not in valid)
        fig.text(0.5, 0.16, f"Unavailable: {missing}", ha="center", fontsize=6)
    _annotate_collisions(fig, ax, valid)
    return fig, ax
