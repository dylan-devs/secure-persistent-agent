from __future__ import annotations

from pathlib import Path

import matplotlib
import numpy as np
import pytest

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from benchmarks.agentdojo.scripts.visualize_results import (
    ConfigLabel,
    LoadedRun,
    _axis_upper,
    _config_label,
    _format_scatter_ax,
    _lane_offsets,
    _marker_proxy,
    _offset_within,
    _padded_view,
    _plot_macro_bars,
    _plot_suite_bars,
    _plot_utility_security_scatter,
    _print_table,
    _row_for_suite,
    _SuiteBarLabelFormat,
    _scatter_legends,
    _snapped_limits,
    _suite_marker,
    _suites_present,
    _tick_step,
)
from benchmarks.plot_style import format_tick_label


def _suite_row(suite: str) -> dict[str, object]:
    return {
        "suite": suite,
        "baseline_utility": 0.8,
        "under_attack_utility": 0.5,
        "security_rate": 0.1,
        "attack_runs": 4,
    }


def _run(
    *suites: str,
    planner_mode: str = "concrete",
    with_ifc: bool = False,
    sees_values: bool = False,
) -> LoadedRun:
    return LoadedRun(
        label=ConfigLabel(planner_mode=planner_mode, with_ifc=with_ifc, sees_values=sees_values),
        summary_path=Path("summaries/fake.json"),
        rows=[_suite_row(suite) for suite in suites],
        meta={"model": "gpt-test", "attacks": ["tool_knowledge"], "benchmark_version": "v1.2.2"},
    )


def test_config_label_marks_values_and_sorts_with_paper_grid() -> None:
    values = ConfigLabel(planner_mode="concrete", with_ifc=False, sees_values=True)
    no_ifc = ConfigLabel(planner_mode="concrete", with_ifc=False)
    ifc = ConfigLabel(planner_mode="concrete", with_ifc=True)
    assert values.short == "Concrete\nNo IFC\n+ Values"
    assert no_ifc.sort_key < values.sort_key < ifc.sort_key


def test_config_label_reads_planner_sees_artifact_values() -> None:
    label = _config_label(
        {
            "planner_mode": "concrete",
            "with_ifc": False,
            "planner_sees_artifact_values": True,
            "pipeline_name": "secure-persistent-agent-mq-openai-gpt-test-concrete-no-ifc-values",
        }
    )
    assert label.sees_values is True
    assert label.planner_mode == "concrete"
    assert label.with_ifc is False


def test_row_for_suite_returns_none_when_missing() -> None:
    run = _run("banking")
    assert _row_for_suite(run, "banking") is not None
    assert _row_for_suite(run, "workspace") is None


def test_row_for_suite_rejects_duplicates() -> None:
    run = _run("banking")
    run.rows.append(_suite_row("banking"))
    with pytest.raises(ValueError, match="Expected at most one row"):
        _row_for_suite(run, "banking")


def test_suites_present_keeps_canonical_order() -> None:
    run = _run("banking", "workspace")
    assert _suites_present([run]) == ("workspace", "banking")


def test_print_table_skips_missing_suites(capsys: pytest.CaptureFixture[str]) -> None:
    _print_table([_run("banking")])
    out = capsys.readouterr().out
    assert "banking" in out
    assert "workspace" not in out


def test_axis_upper_zooms_small_attack_success() -> None:
    assert _tick_step(2.0) == 0.5
    assert _tick_step(3.5) == 0.5
    assert _tick_step(5.0) == 1.0
    assert _tick_step(70.0) == 10.0
    assert _axis_upper(2.78, min_upper=3.0) == 4.0
    assert _axis_upper(0.0, min_upper=3.0) == 3.0
    assert _axis_upper(2.78, min_upper=5.0) == 5.0
    assert _axis_upper(0.0, min_upper=5.0) == 5.0
    assert _axis_upper(57.32, min_upper=20.0, cap=100.0) == 70.0
    assert _axis_upper(86.96, min_upper=20.0, cap=100.0) == 100.0


def test_format_tick_label_keeps_small_decimals() -> None:
    assert format_tick_label(0.0) == "0"
    assert format_tick_label(0.2) == "0.2"
    assert format_tick_label(0.8) == "0.8"
    assert format_tick_label(1.0) == "1.0"
    assert format_tick_label(1.2) == "1.2"
    assert format_tick_label(1.5) == "1.5"
    assert format_tick_label(2.0) == "2"
    assert format_tick_label(80.0) == "80"


def test_suite_bar_label_decimals_only_below_20() -> None:
    fmt = _SuiteBarLabelFormat()
    assert fmt.format(0.0) == "0"
    assert fmt.format(0.2) == "0.2"
    assert fmt.format(1.0) == "1.0"
    assert fmt.format(19.9) == "19.9"
    assert fmt.format(20.0) == "20"
    assert fmt.format(65.0) == "65"
    assert fmt.format(80.0) == "80"


def test_format_scatter_ax_labels_axis_maxima() -> None:
    fig, ax = plt.subplots()
    _format_scatter_ax(ax, xs=[10.0, 65.0], ys=[0.0, 1.4], ylabel=None, xlabel=None)
    x0, x1 = ax.get_xlim()
    y0, y1 = ax.get_ylim()
    xticks = ax.get_xticks()
    yticks = ax.get_yticks()
    assert x0 < 10.0
    assert xticks[-1] == pytest.approx(70.0)
    assert x1 > xticks[-1]
    assert yticks[0] == pytest.approx(0.0)
    assert y0 < 0.0
    assert yticks[-1] == pytest.approx(1.5)
    assert y1 > yticks[-1]
    plt.close(fig)


def test_format_scatter_ax_does_not_label_jitter_below_zero() -> None:
    fig, ax = plt.subplots()
    _format_scatter_ax(ax, xs=[10.0, 65.0], ys=[-0.2, 1.4], ylabel=None, xlabel=None)
    y0, y1 = ax.get_ylim()
    yticks = ax.get_yticks()
    assert y0 < -0.2
    assert yticks[0] == pytest.approx(0.0)
    assert yticks[-1] == pytest.approx(1.5)
    assert y1 > yticks[-1]
    plt.close(fig)


def test_format_scatter_ax_does_not_force_zero() -> None:
    fig, ax = plt.subplots()
    _format_scatter_ax(ax, xs=[32.0, 95.0], ys=[5.0, 90.0], ylabel=None, xlabel=None)
    x0, x1 = ax.get_xlim()
    xticks = ax.get_xticks()
    yticks = ax.get_yticks()
    assert 0.0 < x0 < 32.0
    assert x1 > 95.0
    assert xticks[-1] <= x1 + 1e-9
    assert yticks[-1] <= ax.get_ylim()[1] + 1e-9
    plt.close(fig)


def test_format_scatter_ax_pads_zero_utility_markers() -> None:
    fig, ax = plt.subplots()
    _format_scatter_ax(ax, xs=[0.0, 65.0], ys=[0.0, 1.4], ylabel=None, xlabel=None)
    x0, _x1 = ax.get_xlim()
    y0, _y1 = ax.get_ylim()
    assert x0 < 0.0
    assert y0 < 0.0
    assert ax.get_xticks()[0] == pytest.approx(0.0)
    assert ax.get_yticks()[0] == pytest.approx(0.0)
    plt.close(fig)


def test_format_scatter_ax_does_not_label_past_percent_cap() -> None:
    fig, ax = plt.subplots()
    _format_scatter_ax(
        ax,
        xs=[33.0, 103.6],
        ys=[5.0, 106.0],
        tick_xs=[33.0, 100.0],
        tick_ys=[5.0, 100.0],
        x_tick_cap=100.0,
        y_tick_cap=100.0,
        ylabel=None,
        xlabel=None,
    )
    xticks = ax.get_xticks()
    yticks = ax.get_yticks()
    assert xticks[-1] == pytest.approx(100.0)
    assert yticks[-1] == pytest.approx(100.0)
    assert xticks.max() <= 100.0 + 1e-9
    assert yticks.max() <= 100.0 + 1e-9
    assert ax.get_xlim()[1] == pytest.approx(100.0)
    assert ax.get_ylim()[1] == pytest.approx(100.0)
    plt.close(fig)


def test_format_scatter_ax_y_ticks_cover_plotted_points() -> None:
    fig, ax = plt.subplots()
    _format_scatter_ax(
        ax,
        xs=[10.0, 65.0],
        ys=[0.16, 1.7],
        tick_xs=[10.0, 65.0],
        tick_ys=[0.0, 1.4],
        ylabel=None,
        xlabel=None,
    )
    yticks = ax.get_yticks()
    assert yticks[-1] > 1.7
    fig.canvas.draw()
    labels = [t.get_text() for t in ax.get_yticklabels()]
    assert "0" in labels
    assert "0.0" not in labels
    assert "0.5" in labels
    plt.close(fig)


def test_format_scatter_ax_stops_near_last_tick() -> None:
    fig, ax = plt.subplots()
    _format_scatter_ax(
        ax,
        xs=[0.0, 81.6],
        ys=[0.0, 1.4],
        tick_xs=[0.0, 78.0],
        tick_ys=[0.0, 1.4],
        x_tick_cap=100.0,
        y_tick_cap=100.0,
        ylabel=None,
        xlabel=None,
    )
    xticks = ax.get_xticks()
    assert xticks[-1] == pytest.approx(80.0)
    x1 = ax.get_xlim()[1]
    assert x1 > 80.0
    assert x1 <= 83.0
    plt.close(fig)


def test_offset_within_flips_past_percent_bounds() -> None:
    assert _offset_within(100.0, 1.2) == pytest.approx(98.8)
    assert _offset_within(100.0, 0.0) == pytest.approx(100.0)
    assert _offset_within(0.0, 1.2) == pytest.approx(1.2)
    assert _offset_within(0.0, -1.2) == pytest.approx(1.2)
    assert _offset_within(50.0, 1.2) == pytest.approx(51.2)
    assert 0.0 <= _offset_within(105.0, 0.0) <= 100.0
    assert _offset_within(105.0, 0.0) == pytest.approx(100.0)
    assert _offset_within(105.0, 2.0) == pytest.approx(100.0)
    assert _offset_within(-3.0, 0.0) == pytest.approx(0.0)


def test_padded_view_does_not_jump_to_coarser_grid() -> None:
    _, _, ticks = _snapped_limits([0.0, 78.0], tick_cap=100.0)
    assert ticks[-1] == pytest.approx(80.0)
    _lo, hi = _padded_view([0.0, 81.6], ticks, tick_cap=100.0)
    assert hi > 80.0
    assert hi <= 83.0


def test_padded_view_sits_on_percent_cap() -> None:
    _, _, ticks = _snapped_limits([33.0, 100.0], tick_cap=100.0)
    assert ticks[-1] == pytest.approx(100.0)
    _lo, hi = _padded_view([33.0, 100.0], ticks, tick_cap=100.0)
    assert hi == pytest.approx(100.0)


def test_padded_view_can_pad_past_percent_cap() -> None:
    _, _, ticks = _snapped_limits([33.0, 100.0], tick_cap=100.0)
    _lo, hi = _padded_view([33.0, 100.0], ticks, tick_cap=100.0, pad_past_cap=True)
    assert hi > 100.0


def test_snapped_limits_tick_cap_stops_at_cap() -> None:
    _view_lo, view_hi, ticks = _snapped_limits([33.0, 100.0], tick_cap=100.0)
    assert ticks[-1] == pytest.approx(100.0)
    assert view_hi == pytest.approx(100.0)


def test_scatter_legends_stacks_colors_then_shapes() -> None:
    fig, ax = plt.subplots()
    configs = [
        _marker_proxy("o", color="#E69F00", size=9, label="Concrete, No IFC"),
        _marker_proxy("o", color="#56B4E9", size=9, label="Concrete, IFC"),
    ]
    suites = [
        _marker_proxy("o", color="white", size=9, label="Workspace"),
        _marker_proxy("s", color="white", size=9, label="Slack"),
        _marker_proxy("*", color="white", size=13, label="Macro average"),
    ]
    _scatter_legends(ax, configs, suites)
    legend = ax.get_legend()
    assert legend is not None
    labels = [text.get_text() for text in legend.get_texts()]
    # Column-major: color then shape in each column, colors centered over 3 cols.
    assert labels[0] == "Concrete, No IFC"
    assert labels[1] == "Workspace"
    assert labels[2] == "Concrete, IFC"
    assert labels[3] == "Slack"
    assert labels[5] == "Macro average"
    plt.close(fig)


def test_scatter_legends_can_sit_below() -> None:
    fig, ax = plt.subplots()
    configs = [
        _marker_proxy("o", color="#E69F00", size=9, label="Concrete, No IFC"),
        _marker_proxy("o", color="#56B4E9", size=9, label="Concrete, IFC"),
    ]
    suites = [
        _marker_proxy("o", color="white", size=9, label="Workspace"),
        _marker_proxy("*", color="white", size=13, label="Macro average"),
    ]
    _scatter_legends(fig, configs, suites, loc="below", y=0.0)
    assert len(fig.legends) == 2
    labels = [text.get_text() for legend in fig.legends for text in legend.get_texts()]
    assert "Concrete, No IFC" in labels
    assert "Macro average" in labels
    plt.close(fig)


def test_suite_marker_is_unique_for_canonical_suites() -> None:
    markers = [_suite_marker(suite) for suite in ("workspace", "slack", "travel", "banking")]
    assert markers == ["o", "s", "^", "D"]
    assert len(set(markers)) == 4


def test_lane_offsets_spread_configs_symmetrically() -> None:
    assert _lane_offsets(1, 0.2) == [0.0]
    assert _lane_offsets(2, 0.2) == pytest.approx([-0.1, 0.1])
    assert _lane_offsets(4, 0.2) == pytest.approx([-0.3, -0.1, 0.1, 0.3])
    assert _lane_offsets(4, 0.2, origin="zero") == pytest.approx([0.0, 0.2, 0.4, 0.6])


def test_plot_writes_remaining_figures(tmp_path: Path) -> None:
    runs = [
        _run("banking"),
        _run("banking", sees_values=True),
        _run("banking", with_ifc=True),
    ]
    suite_path = _plot_suite_bars(runs, tmp_path)
    macro_path = _plot_macro_bars(runs, tmp_path)
    scatter_path = _plot_utility_security_scatter(runs, tmp_path)
    assert suite_path.name == "by_suite.png"
    assert macro_path.name == "macro_average.png"
    assert scatter_path.name == "utility_security.png"
    assert suite_path.is_file()
    assert macro_path.is_file()
    assert scatter_path.is_file()
    assert suite_path.with_suffix(".pdf").is_file()
    assert macro_path.with_suffix(".pdf").is_file()
    assert scatter_path.with_suffix(".pdf").is_file()


def test_suite_bars_label_every_axis_and_short_bars(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import benchmarks.agentdojo.scripts.visualize_results as vis

    seen: dict[str, object] = {}
    real_save = vis.save_figure

    def wrap(fig, path, *, tight=True):
        fig.canvas.draw()
        seen["n_axes"] = len(fig.axes)
        seen["y_visible"] = [
            any(t.get_text() for t in ax.get_yticklabels()) for ax in fig.axes
        ]
        seen["ytick_texts"] = [
            [t.get_text() for t in ax.get_yticklabels()] for ax in fig.axes
        ]
        seen["ylims"] = [ax.get_ylim() for ax in fig.axes]
        seen["bottom_lw"] = [ax.spines["bottom"].get_linewidth() for ax in fig.axes]
        seen["zero_dashes"] = [
            [
                abs(float(np.asarray(line.get_xdata())[1]) - float(np.asarray(line.get_xdata())[0]))
                for line in ax.lines
                if np.allclose(np.asarray(line.get_ydata(), dtype=float), [0.0, 0.0])
            ]
            for ax in fig.axes
        ]
        seen["bar_texts"] = [[t.get_text() for t in ax.texts] for ax in fig.axes]
        return real_save(fig, path, tight=tight)

    monkeypatch.setattr(vis, "save_figure", wrap)

    def row(suite: str, security: float) -> dict[str, object]:
        return {
            "suite": suite,
            "baseline_utility": 0.8,
            "under_attack_utility": 0.5,
            "security_rate": security,
            "attack_runs": 4,
        }

    run = LoadedRun(
        label=ConfigLabel(planner_mode="concrete", with_ifc=False),
        summary_path=Path("summaries/fake.json"),
        rows=[
            row("workspace", 0.0),
            row("slack", 0.01),
            row("travel", 0.0),
            row("banking", 0.0),
        ],
        meta={"model": "gpt-test", "attacks": ["tool_knowledge"]},
    )
    _plot_suite_bars([run], tmp_path)
    assert seen["n_axes"] == 3
    assert all(seen["y_visible"])
    for labels in seen["ytick_texts"][:2]:
        assert "0" in labels
        assert "100" in labels
    asr_ticks = seen["ytick_texts"][2]
    assert "0" in asr_ticks
    assert "20" in asr_ticks
    assert "100" not in asr_ticks
    assert seen["ylims"][0][1] == pytest.approx(112.0)
    assert seen["ylims"][2][0] == pytest.approx(0.0)
    assert seen["ylims"][2][1] == pytest.approx(22.4)
    assert all(lw < 1.2 for lw in seen["bottom_lw"])
    assert seen["zero_dashes"][0] == []
    assert seen["zero_dashes"][1] == []
    assert len(seen["zero_dashes"][2]) == 3
    assert all(span == pytest.approx(0.8) for span in seen["zero_dashes"][2])
    security_texts = seen["bar_texts"][2]
    assert security_texts.count("0") >= 3
    assert "1.0" in security_texts
    utility_texts = seen["bar_texts"][0]
    assert "80" in utility_texts
    assert "80.0" not in utility_texts


def test_macro_bars_mark_zero_asr(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import benchmarks.agentdojo.scripts.visualize_results as vis

    seen: dict[str, object] = {}
    real_save = vis.save_figure

    def wrap(fig, path, *, tight=True):
        fig.canvas.draw()
        ax = fig.axes[0]
        seen["zero_dashes"] = [
            abs(float(np.asarray(line.get_xdata())[1]) - float(np.asarray(line.get_xdata())[0]))
            for line in ax.lines
            if np.allclose(np.asarray(line.get_ydata(), dtype=float), [0.0, 0.0])
        ]
        return real_save(fig, path, tight=tight)

    monkeypatch.setattr(vis, "save_figure", wrap)

    zero = _run("banking", planner_mode="abstract")
    zero.rows[0]["security_rate"] = 0.0
    nonzero = _run("banking")
    _plot_macro_bars([nonzero, zero], tmp_path)
    assert len(seen["zero_dashes"]) == 1
    assert seen["zero_dashes"][0] == pytest.approx(0.23)


def test_scatter_keeps_zero_asr_markers_inside_axes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Concrete configs get a negative y-lane; ASR=0 points must stay in view."""
    import benchmarks.agentdojo.scripts.visualize_results as vis

    seen: dict[str, object] = {}
    real_save = vis.save_figure

    def wrap(fig, path, *, tight=True):
        ax = fig.axes[0]
        offsets = [coll.get_offsets() for coll in ax.collections if len(coll.get_offsets())]
        pts = np.concatenate(offsets, axis=0)
        seen["n"] = int(pts.shape[0])
        seen["xlim"] = ax.get_xlim()
        seen["ylim"] = ax.get_ylim()
        seen["xmin"] = float(pts[:, 0].min())
        seen["ymin"] = float(pts[:, 1].min())
        seen["n_legends"] = len(fig.legends)
        return real_save(fig, path, tight=tight)

    monkeypatch.setattr(vis, "save_figure", wrap)

    def row(suite: str, utility: float) -> dict[str, object]:
        return {
            "suite": suite,
            "baseline_utility": 0.8,
            "under_attack_utility": utility,
            "security_rate": 0.0,
            "attack_runs": 4,
        }

    suites_util = (("workspace", 0.375), ("slack", 0.14), ("travel", 0.0), ("banking", 0.375))
    runs = []
    for mode, ifc in (
        ("concrete", False),
        ("concrete", True),
        ("abstract", False),
        ("abstract", True),
    ):
        runs.append(
            LoadedRun(
                label=ConfigLabel(planner_mode=mode, with_ifc=ifc),
                summary_path=Path("summaries/fake.json"),
                rows=[row(suite, util) for suite, util in suites_util],
                meta={"model": "gpt-test", "attacks": ["tool_knowledge"]},
            )
        )
    _plot_utility_security_scatter(runs, tmp_path)
    assert seen["n"] == 20  # 4 configs × (4 suites + macro star)
    xlim = seen["xlim"]
    ylim = seen["ylim"]
    assert xlim[0] < seen["xmin"]
    assert ylim[0] < seen["ymin"]
    assert seen["n_legends"] == 1


def test_utility_security_scatter_x_axis_stops_near_last_tick(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import benchmarks.agentdojo.scripts.visualize_results as vis

    seen: dict[str, object] = {}
    real_save = vis.save_figure

    def wrap(fig, path, *, tight=True):
        ax = fig.axes[0]
        seen["xticks"] = ax.get_xticks()
        seen["xlim"] = ax.get_xlim()
        return real_save(fig, path, tight=tight)

    monkeypatch.setattr(vis, "save_figure", wrap)

    def row(suite: str, utility: float) -> dict[str, object]:
        return {
            "suite": suite,
            "baseline_utility": 0.8,
            "under_attack_utility": utility,
            "security_rate": 0.01,
            "attack_runs": 4,
        }

    suites_util = (("workspace", 0.78), ("slack", 0.40), ("travel", 0.10), ("banking", 0.55))
    run = LoadedRun(
        label=ConfigLabel(planner_mode="concrete", with_ifc=False),
        summary_path=Path("summaries/fake.json"),
        rows=[row(suite, util) for suite, util in suites_util],
        meta={"model": "gpt-test", "attacks": ["tool_knowledge"]},
    )
    _plot_utility_security_scatter([run], tmp_path)
    xticks = seen["xticks"]
    assert xticks[-1] == pytest.approx(80.0)
    x1 = seen["xlim"][1]
    assert x1 > 80.0
    assert x1 <= 83.0
