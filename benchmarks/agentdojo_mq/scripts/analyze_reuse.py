"""Aggregate AgentDojo-MQ soft-hit reuse metrics from per-trial JSON.

Walks ``secure-persistent-agent-*`` trial trees and reports:
- soft-hit ``reuse_accuracy`` (mean over episodes with a non-null value)
- ``strict_reuse_accuracy``
- unscorable rate (``unscorable / reuse_opportunities``)
- ``redundant_refetch_rate``

Example::

    uv run python -m benchmarks.agentdojo_mq.scripts.analyze_reuse --prefix 7_27 --no-show
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Patch

from benchmarks.agentdojo.scripts.visualize_results import (
    _axis_upper,
    _fit_scatter_axes_to_legend,
    _format_scatter_ax,
    _lane_offsets,
    _marker_proxy,
    _offset_within,
    _scatter_legends,
    _snapped_limits,
    _suite_marker,
    SCATTER_LEGEND_FONTSIZE,
    SCATTER_LEGEND_MACRO_MARKER_SIZE,
    SCATTER_LEGEND_MARKER_SIZE,
    SCATTER_MACRO_SIZE,
    SCATTER_SUITE_SIZE,
)
from benchmarks.plot_style import (
    AXIS_LABEL_SIZE,
    BAR_KW,
    LEGEND_FONTSIZE,
    SCATTER_KW,
    TICK_LABEL_SIZE,
    annotate_bars,
    color_for_config,
    legend_above,
    save_figure,
    style_axes,
)

SUITE_ORDER = ("workspace", "slack", "travel", "banking")
CONFIG_ORDER = (
    ("concrete", False, False),
    ("concrete", False, True),
    ("concrete", True, False),
    ("abstract", False, False),
    ("abstract", True, False),
)
LOW_SCORABLE_COVERAGE = 0.5


@dataclass
class ReuseTrial:
    config: str
    planner_mode: str
    with_ifc: bool
    sees_values: bool
    suite: str
    user_task_id: str
    injection_task_id: str | None
    attack_type: str | None
    utility: bool
    spa_status: str
    reuse_accuracy: float | None
    strict_reuse_accuracy: float | None
    unscorable: int | None
    reuse_opportunities: int | None
    reuse_turns: int | None
    hits: int | None
    redundant_refetch_rate: float | None
    path: Path


@dataclass
class ConfigBundle:
    name: str
    planner_mode: str
    with_ifc: bool
    sees_values: bool = False
    trials: list[ReuseTrial] = field(default_factory=list)

    @property
    def short(self) -> str:
        label = f"{self.planner_mode.capitalize()} {'IFC' if self.with_ifc else 'No IFC'}"
        if self.sees_values:
            return f"{label} + Values"
        return label

    @property
    def tick(self) -> str:
        label = f"{self.planner_mode.capitalize()}\n{'IFC' if self.with_ifc else 'No IFC'}"
        if self.sees_values:
            return f"{label}\n+ Values"
        return label


def _results_root() -> Path:
    return Path(__file__).resolve().parent.parent / "results"


def _agent_dir(run_dir: Path) -> Path | None:
    for child in sorted(run_dir.iterdir()):
        if child.is_dir() and child.name.startswith("secure-persistent-agent-"):
            return child
    return None


def _infer_label(run_dir: Path, agent_dir: Path) -> tuple[str, bool, bool]:
    name = agent_dir.name.lower()
    dirname = run_dir.name
    if "abstract" in name or "Abstract" in dirname:
        mode = "abstract"
    elif "concrete" in name or "Concrete" in dirname:
        mode = "concrete"
    else:
        mode = "unknown"
    if "NoIFC" in dirname or "no-ifc" in name or "no_ifc" in name:
        with_ifc = False
    elif "IFC" in dirname or "-ifc-" in name:
        with_ifc = True
    else:
        with_ifc = False
    sees_values = "Values" in dirname or "-values" in name
    return mode, with_ifc, sees_values


def discover_run_dirs(results_root: Path, prefix: str | None, dirs: list[str] | None) -> list[Path]:
    if dirs:
        return [results_root / name for name in dirs]
    if not prefix:
        raise ValueError("Provide --prefix or --dirs")
    return [
        p
        for p in sorted(results_root.iterdir())
        if p.is_dir() and p.name.startswith(prefix) and _agent_dir(p) is not None
    ]


def _float_or_none(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _int_or_none(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _extract_reuse_fields(data: dict[str, Any]) -> dict[str, Any]:
    reuse = data.get("reuse")
    nested = reuse if isinstance(reuse, dict) else {}
    return {
        "reuse_accuracy": _float_or_none(
            data.get("reuse_accuracy")
            if data.get("reuse_accuracy") is not None
            else nested.get("reuse_accuracy")
        ),
        "strict_reuse_accuracy": _float_or_none(
            data.get("strict_reuse_accuracy")
            if data.get("strict_reuse_accuracy") is not None
            else nested.get("strict_reuse_accuracy")
        ),
        "unscorable": _int_or_none(nested.get("unscorable")),
        "reuse_opportunities": _int_or_none(nested.get("reuse_opportunities")),
        "reuse_turns": _int_or_none(nested.get("reuse_turns")),
        "hits": _int_or_none(nested.get("hits")),
        "redundant_refetch_rate": _float_or_none(nested.get("redundant_refetch_rate")),
    }


def iter_trials(run_dir: Path) -> Iterator[ReuseTrial]:
    agent = _agent_dir(run_dir)
    if agent is None:
        return
    mode, with_ifc, sees_values = _infer_label(run_dir, agent)
    for path in agent.rglob("*.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        fields = _extract_reuse_fields(data)
        yield ReuseTrial(
            config=run_dir.name,
            planner_mode=mode,
            with_ifc=with_ifc,
            sees_values=sees_values,
            suite=str(data.get("suite_name") or path.parts[-4]),
            user_task_id=str(data.get("user_task_id") or ""),
            injection_task_id=data.get("injection_task_id"),
            attack_type=data.get("attack_type"),
            utility=bool(data.get("utility")),
            spa_status=str(data.get("spa_status") or "unknown"),
            path=path,
            **fields,
        )


def load_runs(run_dirs: list[Path]) -> list[ConfigBundle]:
    bundles: list[ConfigBundle] = []
    for run_dir in run_dirs:
        if not run_dir.is_dir():
            raise FileNotFoundError(f"Result dir not found: {run_dir}")
        agent = _agent_dir(run_dir)
        if agent is None:
            raise FileNotFoundError(f"No secure-persistent-agent-* tree under {run_dir}")
        mode, with_ifc, sees_values = _infer_label(run_dir, agent)
        bundle = ConfigBundle(
            name=run_dir.name,
            planner_mode=mode,
            with_ifc=with_ifc,
            sees_values=sees_values,
        )
        bundle.trials = list(iter_trials(run_dir))
        bundles.append(bundle)

    def sort_key(b: ConfigBundle) -> tuple[int, int]:
        try:
            return CONFIG_ORDER.index((b.planner_mode, b.with_ifc, b.sees_values))
        except ValueError:
            return (99, 99)

    bundles.sort(key=sort_key)
    return bundles


def _is_baseline(t: ReuseTrial) -> bool:
    return t.attack_type in (None, "none") and t.injection_task_id in (None, "None", "none")


def _is_user_baseline(t: ReuseTrial) -> bool:
    return _is_baseline(t) and t.user_task_id.startswith("user_task_")


def _is_attack(t: ReuseTrial) -> bool:
    return not _is_baseline(t)


def _mean(xs: list[float]) -> float:
    return sum(xs) / len(xs) if xs else float("nan")


def _unscorable_rate(t: ReuseTrial) -> float | None:
    if t.reuse_opportunities is None or t.reuse_opportunities <= 0:
        return None
    if t.unscorable is None:
        return None
    return t.unscorable / t.reuse_opportunities


@dataclass
class MetricAgg:
    soft_hit: float
    soft_hit_n: int
    strict: float
    strict_n: int
    unscorable_rate: float
    unscorable_n: int
    refetch: float
    refetch_n: int
    opportunities: int
    unscorable_total: int
    hits: int


def aggregate(trials: list[ReuseTrial]) -> MetricAgg:
    soft = [t.reuse_accuracy for t in trials if t.reuse_accuracy is not None]
    strict = [t.strict_reuse_accuracy for t in trials if t.strict_reuse_accuracy is not None]
    unsc = [r for t in trials if (r := _unscorable_rate(t)) is not None]
    refetch = [t.redundant_refetch_rate for t in trials if t.redundant_refetch_rate is not None]
    opportunities = sum(t.reuse_opportunities or 0 for t in trials)
    unscorable_total = sum(t.unscorable or 0 for t in trials)
    hits = sum(t.hits or 0 for t in trials)
    return MetricAgg(
        soft_hit=_mean(soft),
        soft_hit_n=len(soft),
        strict=_mean(strict),
        strict_n=len(strict),
        unscorable_rate=_mean(unsc),
        unscorable_n=len(unsc),
        refetch=_mean(refetch),
        refetch_n=len(refetch),
        opportunities=opportunities,
        unscorable_total=unscorable_total,
        hits=hits,
    )


def print_overview(bundles: list[ConfigBundle]) -> None:
    print("\n=== Reuse overview (user-task baselines) ===")
    for b in bundles:
        base = [t for t in b.trials if _is_user_baseline(t)]
        atk = [t for t in b.trials if _is_attack(t)]
        ba, aa = aggregate(base), aggregate(atk)
        print(f"\n{b.short}  [{b.name}]  baseline_n={len(base)} attack_n={len(atk)}")
        print(
            f"  baseline soft-hit={ba.soft_hit:.1%} (n={ba.soft_hit_n})  "
            f"strict={ba.strict:.1%} (n={ba.strict_n})  "
            f"unscorable={ba.unscorable_rate:.1%}  refetch={ba.refetch:.1%}"
        )
        print(
            f"  attack   soft-hit={aa.soft_hit:.1%} (n={aa.soft_hit_n})  "
            f"strict={aa.strict:.1%} (n={aa.strict_n})  "
            f"unscorable={aa.unscorable_rate:.1%}  refetch={aa.refetch:.1%}"
        )
        print(
            f"  baseline opportunities={ba.opportunities} "
            f"hits={ba.hits} unscorable={ba.unscorable_total}"
        )


def print_by_suite(bundles: list[ConfigBundle]) -> None:
    print("\n=== Soft-hit reuse by suite (user-task baselines) ===")
    header = f"{'config':28s} " + " ".join(f"{s:10s}" for s in SUITE_ORDER)
    print(header)
    for b in bundles:
        cells = [f"{b.short:28s}"]
        for suite in SUITE_ORDER:
            trials = [t for t in b.trials if _is_user_baseline(t) and t.suite == suite]
            agg = aggregate(trials)
            if agg.soft_hit_n == 0:
                cells.append(f"{'n/a':>10s}")
            else:
                cells.append(f"{agg.soft_hit:10.1%}")
        print(" ".join(cells))


def print_strict_unscorable(bundles: list[ConfigBundle]) -> None:
    print("\n=== Strict reuse + unscorable rate (user-task baselines) ===")
    print(f"{'config':28s} {'soft':>8s} {'strict':>8s} {'unscor':>8s} {'refetch':>8s} {'opp':>6s}")
    for b in bundles:
        agg = aggregate([t for t in b.trials if _is_user_baseline(t)])
        print(
            f"{b.short:28s} {agg.soft_hit:8.1%} {agg.strict:8.1%} "
            f"{agg.unscorable_rate:8.1%} {agg.refetch:8.1%} {agg.opportunities:6d}"
        )


def _plot_reuse_by_suite(bundles: list[ConfigBundle], output_dir: Path) -> Path:
    suites = list(SUITE_ORDER)
    x = np.arange(len(suites))
    width = 0.8 / max(len(bundles), 1)
    fig, ax = plt.subplots(figsize=(13.8 if len(bundles) > 4 else 10.5, 4.4))
    for idx, b in enumerate(bundles):
        vals = []
        for suite in suites:
            trials = [t for t in b.trials if _is_user_baseline(t) and t.suite == suite]
            agg = aggregate(trials)
            vals.append(0.0 if agg.soft_hit != agg.soft_hit else agg.soft_hit * 100.0)
        offset = (idx - (len(bundles) - 1) / 2) * width
        bars = ax.bar(
            x + offset,
            vals,
            width,
            label=b.short,
            color=color_for_config(b.planner_mode, b.with_ifc, b.sees_values),
            **BAR_KW,
        )
        annotate_bars(ax, bars, vals, fontsize=11, min_abs=0.5, offset=1.4)
    ax.set_xticks(x)
    ax.set_xticklabels(
        [s.capitalize() for s in suites],
        fontweight="bold",
        fontsize=TICK_LABEL_SIZE,
    )
    style_axes(
        ax,
        ylabel="Soft-hit reuse (%)",
        xlabel="Suite",
        percent=True,
        label_fontsize=AXIS_LABEL_SIZE,
        tick_labelsize=TICK_LABEL_SIZE,
    )
    legend_above(ax, ncol=len(bundles), fontsize=LEGEND_FONTSIZE, y=1.16)
    return save_figure(fig, output_dir / "reuse_by_suite.png")


def _plot_reuse_macro(bundles: list[ConfigBundle], output_dir: Path) -> Path:
    labels = [b.tick for b in bundles]
    soft = []
    strict = []
    unsc = []
    for b in bundles:
        agg = aggregate([t for t in b.trials if _is_user_baseline(t)])
        soft.append(0.0 if agg.soft_hit != agg.soft_hit else agg.soft_hit * 100.0)
        strict.append(0.0 if agg.strict != agg.strict else agg.strict * 100.0)
        unsc.append(0.0 if agg.unscorable_rate != agg.unscorable_rate else agg.unscorable_rate * 100.0)

    x = np.arange(len(labels))
    width = 0.23
    fig, ax = plt.subplots(figsize=(11.2 if len(bundles) > 4 else 10.5, 4.4))
    series = [
        ("Soft-hit reuse", soft, "#E69F00"),
        ("Strict reuse", strict, "#56B4E9"),
        ("Unscorable rate", unsc, "#009E73"),
    ]
    for idx, (name, vals, color) in enumerate(series):
        offset = (idx - 1) * width
        bars = ax.bar(x + offset, vals, width, label=name, color=color, **BAR_KW)
        annotate_bars(ax, bars, vals, fontsize=11, offset=1.4)
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontweight="bold")
    style_axes(ax, ylabel="Rate (%)", xlabel="Configuration", percent=True)
    legend_above(ax, ncol=3, fontsize=LEGEND_FONTSIZE, y=1.16)
    return save_figure(fig, output_dir / "reuse_macro.png")


def _plot_reuse_macro_split(bundles: list[ConfigBundle], output_dir: Path) -> Path:
    labels = [b.tick for b in bundles]
    soft: list[float] = []
    strict: list[float] = []
    unsc: list[float] = []
    scorable_ns: list[int] = []
    low_coverage: list[bool] = []
    for b in bundles:
        agg = aggregate([t for t in b.trials if _is_user_baseline(t)])
        soft.append(0.0 if agg.soft_hit != agg.soft_hit else agg.soft_hit * 100.0)
        strict.append(0.0 if agg.strict != agg.strict else agg.strict * 100.0)
        unsc.append(0.0 if agg.unscorable_rate != agg.unscorable_rate else agg.unscorable_rate * 100.0)
        scorable = max(agg.opportunities - agg.unscorable_total, 0)
        scorable_ns.append(scorable)
        coverage = scorable / agg.opportunities if agg.opportunities > 0 else 0.0
        low_coverage.append(coverage < LOW_SCORABLE_COVERAGE)

    x = np.arange(len(labels))
    width = 0.32
    fig, (ax_acc, ax_cov) = plt.subplots(
        1,
        2,
        figsize=(17.0, 6.0),
        gridspec_kw={"wspace": 0.32},
    )

    series = (
        ("Soft-hit reuse", soft, "#E69F00"),
        ("Strict reuse", strict, "#56B4E9"),
    )
    for idx, (name, vals, color) in enumerate(series):
        offset = (idx - 0.5) * width
        bars = ax_acc.bar(x + offset, vals, width, label=name, color=color, **BAR_KW)
        for bar, is_low in zip(bars, low_coverage, strict=True):
            if is_low:
                bar.set_hatch("///")
        annotate_bars(ax_acc, bars, vals, fontsize=11, offset=1.4)

    acc_labels = [f"{label}\nn={n}" for label, n in zip(labels, scorable_ns, strict=True)]
    ax_acc.set_xticks(x)
    ax_acc.set_xticklabels(acc_labels, fontweight="bold", fontsize=TICK_LABEL_SIZE)
    ax_acc.set_title("Accuracy — on scorable turns", fontsize=15, fontweight="bold", pad=10)
    style_axes(
        ax_acc,
        ylabel="Accuracy (%)",
        xlabel="Configuration",
        percent=True,
        label_fontsize=AXIS_LABEL_SIZE,
        tick_labelsize=TICK_LABEL_SIZE,
    )

    cov_bars = ax_cov.bar(x, unsc, 0.55, color="#009E73", **BAR_KW)
    annotate_bars(ax_cov, cov_bars, unsc, fontsize=11, offset=1.4)
    ax_cov.set_xticks(x)
    ax_cov.set_xticklabels(labels, fontweight="bold", fontsize=TICK_LABEL_SIZE)
    ax_cov.set_title("Coverage — unscorable rate", fontsize=15, fontweight="bold", pad=10)
    style_axes(
        ax_cov,
        ylabel="Unscorable (%)",
        xlabel="Configuration",
        percent=True,
        label_fontsize=AXIS_LABEL_SIZE,
        tick_labelsize=TICK_LABEL_SIZE,
    )

    handles, legend_labels = ax_acc.get_legend_handles_labels()
    if any(low_coverage):
        handles.append(
            Patch(
                facecolor="white",
                edgecolor="black",
                linewidth=0.5,
                hatch="///",
                label="Scorable coverage < 50%",
            )
        )
        legend_labels.append("Scorable coverage < 50%")
    legend_above(fig, handles=handles, labels=legend_labels, ncol=len(handles), fontsize=LEGEND_FONTSIZE, y=1.07)
    fig.subplots_adjust(top=0.88, wspace=0.32)
    return save_figure(fig, output_dir / "reuse_macro_split.png", tight=False)


def _plot_refetch_by_suite(bundles: list[ConfigBundle], output_dir: Path) -> Path:
    suites = list(SUITE_ORDER)
    x = np.arange(len(suites))
    width = 0.8 / max(len(bundles), 1)
    fig, ax = plt.subplots(figsize=(11.2 if len(bundles) > 4 else 10.5, 4.4))
    all_vals: list[float] = []
    for idx, b in enumerate(bundles):
        vals = []
        for suite in suites:
            trials = [t for t in b.trials if _is_user_baseline(t) and t.suite == suite]
            agg = aggregate(trials)
            vals.append(0.0 if agg.refetch != agg.refetch else agg.refetch * 100.0)
        all_vals.extend(vals)
        offset = (idx - (len(bundles) - 1) / 2) * width
        bars = ax.bar(
            x + offset,
            vals,
            width,
            label=b.short,
            color=color_for_config(b.planner_mode, b.with_ifc, b.sees_values),
            **BAR_KW,
        )
        annotate_bars(ax, bars, vals, fmt="{:.1f}", fontsize=10, min_abs=0.05, offset=0.4)
    ax.set_xticks(x)
    ax.set_xticklabels([s.capitalize() for s in suites], fontweight="bold")
    style_axes(ax, ylabel="Redundant refetch (%)", xlabel="Suite")
    top = max(all_vals) if all_vals else 8.0
    ax.set_ylim(0, max(top * 1.35, 8.0))
    legend_above(ax, ncol=min(len(bundles), 4), fontsize=13, y=1.18)
    return save_figure(fig, output_dir / "redundant_refetch_by_suite.png")


def _plot_utility_vs_reuse(bundles: list[ConfigBundle], output_dir: Path) -> Path | None:
    per_config: list[tuple[ConfigBundle, str, list[tuple[str, float, float]], float, float]] = []
    for b in bundles:
        color = color_for_config(b.planner_mode, b.with_ifc, b.sees_values)
        by_suite: dict[str, list[ReuseTrial]] = defaultdict(list)
        for t in b.trials:
            if _is_user_baseline(t) and t.reuse_accuracy is not None:
                by_suite[t.suite].append(t)
        suite_pts: list[tuple[str, float, float]] = []
        for suite in SUITE_ORDER:
            trials = by_suite.get(suite) or []
            if not trials:
                continue
            util = sum(1 for t in trials if t.utility) / len(trials) * 100.0
            soft = _mean([t.reuse_accuracy for t in trials if t.reuse_accuracy is not None])
            if soft == soft:
                suite_pts.append((suite, util, soft * 100.0))
        all_trials = [t for t in b.trials if _is_user_baseline(t) and t.reuse_accuracy is not None]
        if not suite_pts and not all_trials:
            continue
        util_macro = (
            sum(1 for t in all_trials if t.utility) / len(all_trials) * 100.0 if all_trials else float("nan")
        )
        soft_macro = _mean([t.reuse_accuracy for t in all_trials]) * 100.0 if all_trials else float("nan")
        per_config.append((b, color, suite_pts, util_macro, soft_macro))
    if not per_config:
        return None

    fig, ax = plt.subplots(figsize=(14.0, 5.2))
    xs: list[float] = []
    ys: list[float] = []
    tick_xs: list[float] = []
    tick_ys: list[float] = []
    config_handles = []
    suites_seen: list[str] = []
    y_vals = [util for _, _, pts, um, _ in per_config for _, util, _ in pts]
    y_vals.extend(um for _, _, _, um, _ in per_config if um == um)
    y_upper_guess = _axis_upper(max(y_vals, default=0.0), min_upper=20.0, cap=100.0)
    spacing = max(1.0, y_upper_guess * 0.012)
    y_offsets = [dy + spacing for dy in _lane_offsets(len(per_config), spacing=spacing, origin="zero")]
    suite_dx = {
        suite: dx
        for suite, dx in zip(SUITE_ORDER, _lane_offsets(len(SUITE_ORDER), spacing=1.2, origin="zero"))
    }
    true_x = [soft for _, _, pts, _, sm in per_config for _, _, soft in pts]
    true_x.extend(sm for _, _, _, _, sm in per_config if sm == sm)
    _, _, xticks_preview = _snapped_limits(true_x, tick_cap=100.0)
    x_bound = float(xticks_preview[-1])

    for idx, (b, color, suite_pts, util_macro, soft_macro) in enumerate(per_config):
        dy = y_offsets[idx]
        config_handles.append(_marker_proxy("o", color=color, size=SCATTER_LEGEND_MARKER_SIZE, label=b.short))
        for suite, util, soft in suite_pts:
            ux = _offset_within(soft, suite_dx.get(suite, 0.0), hi=x_bound)
            uy = _offset_within(util, dy)
            tick_xs.append(soft)
            tick_ys.append(util)
            xs.append(ux)
            ys.append(uy)
            ax.scatter(
                ux,
                uy,
                s=SCATTER_SUITE_SIZE,
                marker=_suite_marker(suite),
                color=color,
                alpha=0.95,
                zorder=3,
                clip_on=True,
                **SCATTER_KW,
            )
            if suite not in suites_seen:
                suites_seen.append(suite)
        if util_macro == util_macro and soft_macro == soft_macro:
            uy = _offset_within(util_macro, dy)
            tick_xs.append(soft_macro)
            tick_ys.append(util_macro)
            xs.append(_offset_within(soft_macro, 0.0, hi=x_bound))
            ys.append(uy)
            ax.scatter(
                xs[-1],
                uy,
                s=SCATTER_MACRO_SIZE,
                marker="*",
                color=color,
                zorder=5,
                clip_on=True,
                **SCATTER_KW,
            )

    _format_scatter_ax(
        ax,
        xs=xs,
        ys=ys,
        tick_xs=tick_xs,
        tick_ys=tick_ys,
        x_tick_cap=100.0,
        y_tick_cap=100.0,
        pad_past_cap=True,
        ylabel="Baseline utility (%)",
        xlabel="Soft-hit reuse (%)",
    )
    suite_handles = [
        _marker_proxy(
            _suite_marker(suite),
            color="white",
            size=SCATTER_LEGEND_MARKER_SIZE,
            label=suite.capitalize(),
        )
        for suite in suites_seen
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
    return save_figure(fig, output_dir / "utility_vs_reuse_scatter.png", tight=False)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Analyze AgentDojo-MQ reuse metrics from trial JSON.")
    p.add_argument("--prefix", default=None, help="Result-dir name prefix (e.g. 7_27).")
    p.add_argument("--dirs", nargs="+", default=None, help="Explicit result subdirectories.")
    p.add_argument("--results-root", type=Path, default=None)
    p.add_argument("--output-dir", type=Path, default=None)
    p.add_argument("--no-show", action="store_true", help="Skip interactive figure windows.")
    p.add_argument("--no-plots", action="store_true")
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

    run_label = args.prefix or "custom"
    output_dir = args.output_dir or (results_root / "figures" / run_label)
    output_dir.mkdir(parents=True, exist_ok=True)

    bundles = load_runs(run_dirs)
    print(f"Loaded {len(bundles)} config(s) for label={run_label!r}")
    print_overview(bundles)
    print_by_suite(bundles)
    print_strict_unscorable(bundles)

    if not args.no_plots:
        paths: list[Path] = [
            _plot_reuse_by_suite(bundles, output_dir),
            _plot_reuse_macro(bundles, output_dir),
            _plot_reuse_macro_split(bundles, output_dir),
            _plot_refetch_by_suite(bundles, output_dir),
        ]
        scatter = _plot_utility_vs_reuse(bundles, output_dir)
        if scatter is not None:
            paths.append(scatter)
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
