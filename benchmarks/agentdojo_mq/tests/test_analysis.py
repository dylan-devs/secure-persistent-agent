"""Scorable-episode selection and undefined reuse plotting regressions."""

import math
from dataclasses import replace
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pytest

from benchmarks.agentdojo_mq.scripts import analyze_reuse as reuse


def trial(**changes):
    base = reuse.ReuseTrial(
        config="test", planner_mode="concrete", with_ifc=False, sees_values=False,
        suite="travel", user_task_id="user_task_0", injection_task_id=None,
        attack_type=None, utility=False, spa_status="executed", reuse_accuracy=0.5,
        strict_reuse_accuracy=0.25, unscorable=1, reuse_opportunities=2, reuse_turns=1,
        hits=1, redundant_refetch_rate=None, path=Path("test.json"),
    )
    return replace(base, **changes)


def bundle(trials):
    return reuse.ConfigBundle("test", "concrete", False, trials=trials)


def test_same_scorable_subset_for_both_axes_including_failures():
    b = bundle([
        trial(utility=False, reuse_accuracy=1),  # Failed task and partly unscorable dependencies included.
        trial(utility=True, reuse_accuracy=0),   # A measured zero is included.
        trial(utility=True, reuse_accuracy=None),
        trial(user_task_id="injection_task_0", utility=True, reuse_accuracy=1),
        trial(attack_type="tool_knowledge", injection_task_id="injection_task_0", utility=True),
    ])
    points, configs = reuse.utility_reuse_points([b])
    assert len(reuse.scorable_baselines(b)) == 2
    assert "n=2" in configs[0].label
    assert all((p.x, p.y) == (50, 50) for p in points)


def test_empty_scorable_subset_remains_undefined_and_has_count():
    b = bundle([trial(reuse_accuracy=None)])
    points, configs = reuse.utility_reuse_points([b])
    assert len(points) == 1 and points[0].suite == "aggregate"
    assert math.isnan(points[0].x) and math.isnan(points[0].y)
    assert "n=0" in configs[0].label
    assert math.isnan(reuse.aggregate(b.trials).soft_hit)


def test_unknown_included_utility_remains_undefined():
    points, _ = reuse.utility_reuse_points([bundle([trial(utility=None)])])
    assert all(math.isnan(p.y) for p in points)
    assert all(p.x == 50 for p in points)


def test_nonfinite_reuse_is_undefined():
    assert math.isnan(reuse.aggregate([trial(reuse_accuracy=math.inf)]).soft_hit)


def test_split_counts_are_episode_counts(monkeypatch, tmp_path):
    captured = []
    monkeypatch.setattr(reuse, "save_figure", lambda fig, path, **kwargs: captured.append(fig) or path)
    reuse._plot_reuse_macro_split([bundle([trial(), trial(reuse_accuracy=None)])], tmp_path)
    labels = [t.get_text() for t in captured[0].axes[0].get_xticklabels()]
    assert "soft n=1\nstrict n=2" in labels[0]
    plt.close(captured[0])


@pytest.mark.parametrize("plotter", [reuse._plot_reuse_by_suite, reuse._plot_reuse_macro, reuse._plot_reuse_macro_split])
def test_unknown_reuse_is_never_zero_in_figures(plotter, monkeypatch, tmp_path):
    captured = []
    monkeypatch.setattr(reuse, "save_figure", lambda fig, path, **kwargs: captured.append(fig) or path)
    plotter([bundle([trial(reuse_accuracy=None, strict_reuse_accuracy=None, reuse_opportunities=0)])], tmp_path)
    ax = captured[0].axes[0]
    assert all(math.isnan(p.get_height()) for p in ax.patches)
    assert any(t.get_text() == "n/a" for t in ax.texts)
    plt.close(captured[0])


def test_overview_reports_full_and_conditional_utility(capsys):
    reuse.print_overview([bundle([trial(utility=False), trial(utility=True, reuse_accuracy=None)])])
    out = capsys.readouterr().out
    assert "full-baseline utility=50.0%" in out
    assert "scorable reuse=0.0% (included episodes n=1)" in out
