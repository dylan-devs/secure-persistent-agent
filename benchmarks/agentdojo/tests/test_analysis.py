"""Regression checks for metric denominators and measured plot coordinates."""

import math
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pytest

from benchmarks.evaluation_metrics import weighted_metric
from benchmarks.evaluation_scatter import ScatterConfig, ScatterPoint, draw_scatter
from benchmarks.agentdojo.scripts import compare_results as compare
from benchmarks.agentdojo.scripts import visualize_results as vis


@pytest.mark.parametrize("metric, expected", [
    ("baseline_utility", 0.25),
    ("under_attack_utility", 0.8),
    ("security_rate", 0.08),
])
def test_metric_specific_weights(metric, expected):
    rows = [
        dict(baseline_runs=1, attack_runs=8, baseline_utility=1, under_attack_utility=1, security_rate=0.1),
        dict(baseline_runs=3, attack_runs=2, baseline_utility=0, under_attack_utility=0, security_rate=0),
    ]
    assert vis._weighted_mean(rows, metric) == pytest.approx(expected)
    assert compare._weighted({"rows": rows}, metric) == pytest.approx(expected)


@pytest.mark.parametrize("rows", [
    [], [{}], [{"baseline_runs": None, "baseline_utility": 1}],
    [{"baseline_runs": 0}], [{"baseline_runs": 2}],
    [{"baseline_runs": 2, "baseline_utility": None}],
    [{"baseline_runs": 2, "baseline_utility": math.nan}],
    [{"baseline_runs": 2, "baseline_utility": math.inf}],
    [{"attack_runs": 3, "baseline_utility": 1}],
    [{"baseline_runs": 1, "baseline_utility": 1}, {"baseline_runs": 1}],
])
def test_unavailable_metrics_remain_undefined(rows):
    assert math.isnan(vis._weighted_mean(rows, "baseline_utility"))
    assert math.isnan(compare._weighted({"rows": rows}, "baseline_utility"))


def test_zero_weight_metric_can_be_missing():
    assert weighted_metric([{"baseline_runs": 0}, {"baseline_runs": 2, "baseline_utility": 0.5}], "baseline_utility") == 0.5


def test_zero_weight_undefined_metric_is_ignored():
    rows = [{"attack_runs": 0, "security_rate": None}, {"attack_runs": 3, "security_rate": 0}]
    assert weighted_metric(rows, "security_rate") == 0


def test_missing_attack_counts_cannot_use_baseline_counts():
    row = {"baseline_runs": 4, "under_attack_utility": 1, "security_rate": 0}
    assert math.isnan(weighted_metric([row], "under_attack_utility"))
    assert math.isnan(weighted_metric([row], "security_rate"))


@pytest.mark.parametrize("count", [-1, 1.5])
def test_invalid_trial_counts_rejected(count):
    with pytest.raises(ValueError):
        weighted_metric([{"baseline_runs": count, "baseline_utility": 1}], "baseline_utility")


def test_baseline_only_has_no_attacked_metrics():
    summary = {"baseline_only": True, "rows": [{"baseline_runs": 3, "baseline_utility": 1}]}
    assert compare._weighted(summary, "baseline_utility") == 1
    assert math.isnan(compare._weighted(summary, "under_attack_utility"))
    assert math.isnan(compare._weighted(summary, "security_rate"))


def test_delta_chart_does_not_draw_unknown_as_zero(monkeypatch, tmp_path):
    captured = []
    monkeypatch.setattr(compare, "save_figure", lambda fig, path: captured.append(fig) or path)
    key = ("concrete", False, False)
    summary = {key: {"rows": [{"baseline_runs": 1, "attack_runs": 1, "baseline_utility": None}]}}
    compare.plot_delta_bars(summary, summary, "SQ", "MQ", tmp_path)
    ax = captured[0].axes[0]
    assert all(math.isnan(p.get_height()) for p in ax.patches)
    assert [t.get_text() for t in ax.texts] == ["n/a"] * 3
    plt.close(captured[0])


def test_exact_coordinates_stars_coincidences_and_boundaries():
    c1, c2 = ScatterConfig("A-N", "Abstract No IFC", "#009E73"), ScatterConfig("A-I", "Abstract IFC", "#0072B2")
    points = [
        ScatterPoint(c1, "travel", 0, 0, "^"), ScatterPoint(c2, "travel", 0, 0, "^"),
        ScatterPoint(c1, "aggregate", 100, 100, "*"), ScatterPoint(c2, "aggregate", 100, 100, "*"),
        ScatterPoint(c1, "workspace", 35.125, 0, "o"),
    ]
    fig, ax = draw_scatter(points, [c1, c2], xlabel="Utility (%)", ylabel="ASR (%)")
    expected = {p.identity: (p.x, p.y) for p in points}
    assert len(ax.collections) == len(points)
    for collection in ax.collections:
        np.testing.assert_array_equal(collection.get_offsets(), [expected[collection.get_gid()]])
    assert ax.get_xlim()[0] < 0 and ax.get_xlim()[1] > 100
    assert ax.get_ylim()[0] < 0 and ax.get_ylim()[1] > 100
    assert all(0 <= v <= 100 for v in [*ax.get_xticks(), *ax.get_yticks()])
    assert all("(coincident)" not in t.get_text() for t in ax.texts)
    assert all("=" not in t.get_text() for t in ax.texts)
    assert any("A-N/T\nA-I/T" in t.get_text() for t in ax.texts)
    assert any("A-N/Agg\nA-I/Agg" in t.get_text() for t in ax.texts)
    assert all(t.xy in expected.values() for t in ax.texts)
    plt.close(fig)


def test_unavailable_scatter_is_identified_and_omitted():
    config = ScatterConfig("C-N", "Concrete No IFC", "#E69F00")
    fig, ax = draw_scatter([ScatterPoint(config, "aggregate", math.nan, 0, "*")], [config], xlabel="x", ylabel="y")
    assert not ax.collections
    assert any("Unavailable: C-N/aggregate" in t.get_text() for t in fig.texts)
    plt.close(fig)


def test_zero_bar_marker_ignores_undefined():
    fig, ax = plt.subplots()
    bars = ax.bar([0, 1], [0, math.nan])
    vis._mark_zero_bars(ax, bars, [0, math.nan])
    assert len(ax.lines) == 1
    plt.close(fig)
