"""Publication-style matplotlib helpers for benchmark figures.

Conventions follow ``scripts/figure_example.py``: bold Arial (with fallback),
Okabe–Ito colors, black bar edges, dashed y-grid, no top/right spines, and
PNG @ 600 dpi plus PDF. Legends sit above the axes.
"""

from __future__ import annotations

from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib import font_manager

# Okabe–Ito colorblind-safe palette (orange, sky blue, green, blue, ...).
PALETTE = (
    "#E69F00",
    "#56B4E9",
    "#009E73",
    "#0072B2",
    "#D55E00",
    "#CC79A7",
    "#F0E442",
    "#000000",
)

BAR_KW = {
    "edgecolor": "black",
    "linewidth": 0.5,
}

SCATTER_KW = {
    "edgecolors": "black",
    "linewidths": 0.5,
}

_CONFIG_COLORS: dict[tuple[str, bool, bool], str] = {
    ("concrete", False, False): "#E69F00",
    ("concrete", True, False): "#56B4E9",
    ("abstract", False, False): "#009E73",
    ("abstract", True, False): "#0072B2",
    ("concrete", False, True): "#D55E00",
    ("abstract", False, True): "#CC79A7",
    ("react", False, False): "#CC79A7",
    ("react_tool_filter", False, False): "#D55E00",
}

LEGEND_FONTSIZE = 16
AXIS_LABEL_SIZE = 16
TICK_LABEL_SIZE = 16

STATUS_COLORS = {
    "executed": "#009E73",
    "tool_failed": "#E69F00",
    "agent_failed": "#D55E00",
    "validation_failed": "#56B4E9",
    "schema_failed": "#0072B2",
    "execution_failed": "#CC79A7",
    "qllm_failed": "#F0E442",
    "tool_mapping_failed": "#999999",
    "ifc_failed": "#000000",
    "other": "#882255",
}


@lru_cache(maxsize=1)
def _font_family() -> str:
    names = {font.name for font in font_manager.fontManager.ttflist}
    for candidate in ("Arial", "Helvetica", "DejaVu Sans"):
        if candidate in names:
            return candidate
    return "sans-serif"


def apply_style() -> None:
    plt.rcParams.update(
        {
            "font.family": _font_family(),
            "font.weight": "bold",
            "axes.labelweight": "bold",
            "axes.titleweight": "bold",
            "axes.spines.top": False,
            "axes.spines.right": False,
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
            "savefig.dpi": 600,
            "savefig.bbox": "tight",
        }
    )


def colors_for(n: int) -> list[str]:
    return [PALETTE[i % len(PALETTE)] for i in range(n)]


def color_for_config(planner_mode: str, with_ifc: bool, sees_values: bool = False) -> str:
    key = (planner_mode.lower(), bool(with_ifc), bool(sees_values))
    if key in _CONFIG_COLORS:
        return _CONFIG_COLORS[key]
    return PALETTE[sum(ord(ch) for ch in planner_mode) % (len(PALETTE) - 1)]


def as_percent(values: Sequence[float]) -> list[float]:
    return [float(v) * 100.0 for v in values]


def style_axes(
    ax: plt.Axes,
    *,
    ylabel: str | None = None,
    xlabel: str | None = None,
    percent: bool = False,
    headroom: bool = True,
    y_grid: bool = True,
    x_grid: bool = False,
    percent_axis: str = "y",
    label_fontsize: int = AXIS_LABEL_SIZE,
    tick_labelsize: int | None = None,
) -> None:
    if ylabel:
        ax.set_ylabel(ylabel, fontsize=label_fontsize, fontweight="bold")
    if xlabel:
        ax.set_xlabel(xlabel, fontsize=label_fontsize, fontweight="bold")
    upper = 112 if headroom else 100
    ticks = np.arange(0, 101, 20)
    if percent and percent_axis == "x":
        ax.set_xlim(-14, upper)
        ax.set_xticks(ticks)
        x_tick_size = TICK_LABEL_SIZE if tick_labelsize is None else tick_labelsize
        y_tick_size = 14 if tick_labelsize is None else tick_labelsize
        ax.tick_params(axis="x", labelsize=x_tick_size)
        ax.tick_params(axis="y", length=0, pad=7, labelsize=y_tick_size)
        ax.margins(y=0.22)
    else:
        if percent:
            ax.set_ylim(0, upper)
            ax.set_yticks(ticks)
        y_tick_size = TICK_LABEL_SIZE if tick_labelsize is None else tick_labelsize
        x_tick_size = 14 if tick_labelsize is None else tick_labelsize
        ax.tick_params(axis="y", labelsize=y_tick_size)
        ax.tick_params(axis="x", length=0, pad=7, labelsize=x_tick_size)
        ax.margins(x=0.025)
    ax.set_axisbelow(True)
    if y_grid:
        ax.grid(axis="y", linestyle="--", linewidth=0.6, alpha=0.35)
    if x_grid:
        ax.grid(axis="x", linestyle="--", linewidth=0.6, alpha=0.35)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    for label in (*ax.get_xticklabels(), *ax.get_yticklabels()):
        label.set_fontweight("bold")


def style_heatmap_ax(ax: plt.Axes) -> None:
    ax.tick_params(axis="both", length=0, pad=6, labelsize=13)
    for label in (*ax.get_xticklabels(), *ax.get_yticklabels()):
        label.set_fontweight("bold")
    ax.set_title(ax.get_title(), fontsize=15, fontweight="bold", pad=10)


def _legend(
    target: plt.Axes | plt.Figure,
    *,
    loc: str,
    bbox_to_anchor: tuple[float, float],
    ncol: int | None,
    handles: Sequence | None,
    labels: Sequence[str] | None,
    fontsize: int,
    bbox_transform=None,
) -> None:
    if handles is None or labels is None:
        handles, labels = target.get_legend_handles_labels()
    if ncol is None:
        ncol = min(max(len(handles), 1), 4)
    kwargs: dict = {
        "loc": loc,
        "bbox_to_anchor": bbox_to_anchor,
        "ncol": ncol,
        "frameon": False,
        "columnspacing": 1.5,
        "handlelength": 1.6,
        "borderaxespad": 0.0,
        "prop": {"size": fontsize, "weight": "bold"},
    }
    if bbox_transform is not None:
        kwargs["bbox_transform"] = bbox_transform
    target.legend(handles, labels, **kwargs)


def format_tick_label(value: float, _pos: object | None = None) -> str:
    """Axis/marker text: 0 stays ``0``; (0, 1.5) keep one decimal; other wholes are ints."""
    if abs(value) < 1e-9:
        return "0"
    if 0 < abs(value) < 1.5:
        return f"{value:.1f}"
    if abs(value - round(value)) < 1e-9:
        return f"{int(round(value))}"
    return f"{value:.1f}"


def legend_above(
    target: plt.Axes | plt.Figure,
    ncol: int | None = None,
    *,
    handles: Sequence | None = None,
    labels: Sequence[str] | None = None,
    y: float = 1.16,
    fontsize: int = LEGEND_FONTSIZE,
    loc: str = "upper center",
    bbox_transform=None,
) -> None:
    _legend(
        target,
        loc=loc,
        bbox_to_anchor=(0.5, y),
        ncol=ncol,
        handles=handles,
        labels=labels,
        fontsize=fontsize,
        bbox_transform=bbox_transform,
    )


def legend_below(
    target: plt.Axes | plt.Figure,
    ncol: int | None = None,
    *,
    handles: Sequence | None = None,
    labels: Sequence[str] | None = None,
    y: float = 0.0,
    fontsize: int = LEGEND_FONTSIZE,
) -> None:
    _legend(
        target,
        loc="upper center",
        bbox_to_anchor=(0.5, y),
        ncol=ncol,
        handles=handles,
        labels=labels,
        fontsize=fontsize,
    )


def annotate_bars(
    ax: plt.Axes,
    bars,
    values: Sequence[float],
    *,
    fmt: str = "{:.1f}",
    fontsize: int = 11,
    rotation: int = 0,
    min_abs: float = 0.0,
    offset: float = 1.5,
) -> None:
    for bar, value in zip(bars, values, strict=True):
        if value != value or abs(value) < min_abs:
            continue
        x = bar.get_x() + bar.get_width() / 2
        if value >= 0:
            y = value + offset
            va = "bottom"
        else:
            y = value - offset
            va = "top"
        ax.text(
            x,
            y,
            fmt.format(value),
            ha="center",
            va=va,
            fontsize=fontsize,
            fontweight="bold",
            rotation=rotation,
            color="black",
        )


def reference_line(ax: plt.Axes, y: float, label: str | None = None) -> None:
    ax.axhline(
        y=y,
        color="black",
        linestyle="--",
        linewidth=1.3,
        label=label,
        zorder=0,
    )


def save_figure(fig: plt.Figure, path: Path, *, tight: bool = True) -> Path:
    apply_style()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if tight:
        fig.tight_layout()
    fig.savefig(path, dpi=600, bbox_inches="tight")
    fig.savefig(path.with_suffix(".pdf"), bbox_inches="tight")
    plt.close(fig)
    return path


apply_style()
