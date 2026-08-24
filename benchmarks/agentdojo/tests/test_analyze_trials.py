from __future__ import annotations

from pathlib import Path

import matplotlib
import numpy as np
import pytest

matplotlib.use("Agg")

from benchmarks.agentdojo.scripts.analyze_trials import (
    ConfigBundle,
    Trial,
    _plot_ifc_cost,
    _plot_ifc_cost_dumbbell,
)


def _trial(
    suite: str,
    *,
    utility: bool,
    planner_mode: str = "concrete",
    with_ifc: bool = False,
) -> Trial:
    return Trial(
        config="fake",
        planner_mode=planner_mode,
        with_ifc=with_ifc,
        sees_values=False,
        suite=suite,
        user_task_id="user_task_0",
        injection_task_id=None,
        attack_type=None,
        utility=utility,
        security=False,
        spa_status="executed",
        spa_error_type=None,
        spa_error=None,
        duration=1.0,
        path=Path("fake.json"),
    )


def _bundle(planner_mode: str, with_ifc: bool, utilities: dict[str, list[bool]]) -> ConfigBundle:
    trials = [
        _trial(suite, utility=u, planner_mode=planner_mode, with_ifc=with_ifc)
        for suite, vals in utilities.items()
        for u in vals
    ]
    return ConfigBundle(
        name=f"{planner_mode}_{'ifc' if with_ifc else 'noifc'}",
        planner_mode=planner_mode,
        with_ifc=with_ifc,
        trials=trials,
    )


def _paired_bundles() -> list[ConfigBundle]:
    return [
        _bundle(
            "concrete",
            False,
            {
                "workspace": [True, True, False],
                "slack": [True, False],
                "travel": [True, True],
                "banking": [True, False, False],
            },
        ),
        _bundle(
            "concrete",
            True,
            {
                "workspace": [True, False, False],
                "slack": [False, False],
                "travel": [True, False],
                "banking": [True, False, False],
            },
        ),
        _bundle(
            "abstract",
            False,
            {
                "workspace": [False, False, False, True],
                "slack": [False],
                "travel": [False],
                "banking": [True, False, False],
            },
        ),
        _bundle(
            "abstract",
            True,
            {
                "workspace": [False, False, False, False],
                "slack": [False],
                "travel": [False],
                "banking": [True, False, False],
            },
        ),
    ]


def test_ifc_cost_dumbbell_writes_variant(tmp_path: Path) -> None:
    path = _plot_ifc_cost_dumbbell(_paired_bundles(), tmp_path)
    assert path is not None
    assert path.is_file()
    assert path.with_suffix(".pdf").is_file()
    assert path.name == "ifc_utility_cost_dumbbell.png"


def test_ifc_cost_bar_still_written(tmp_path: Path) -> None:
    path = _plot_ifc_cost(_paired_bundles(), tmp_path)
    assert path is not None
    assert path.name == "ifc_utility_cost.png"


def test_ifc_cost_marks_zero_bars(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import benchmarks.agentdojo.scripts.analyze_trials as mod

    seen: dict[str, object] = {}
    real_save = mod.save_figure

    def wrap(fig, path, *, tight=True):
        fig.canvas.draw()
        seen["zero_dashes"] = [
            [
                abs(float(np.asarray(line.get_xdata())[1]) - float(np.asarray(line.get_xdata())[0]))
                for line in ax.lines
                if np.allclose(np.asarray(line.get_ydata(), dtype=float), [0.0, 0.0])
            ]
            for ax in fig.axes
        ]
        return real_save(fig, path, tight=tight)

    monkeypatch.setattr(mod, "save_figure", wrap)
    _plot_ifc_cost(_paired_bundles(), tmp_path)
    assert len(seen["zero_dashes"][0]) == 1
    assert len(seen["zero_dashes"][1]) == 5
    assert all(
        span == pytest.approx(0.32)
        for spans in seen["zero_dashes"]
        for span in spans
    )


def test_ifc_cost_dumbbell_returns_none_without_pairs(tmp_path: Path) -> None:
    only_off = [_paired_bundles()[0]]
    assert _plot_ifc_cost_dumbbell(only_off, tmp_path) is None


def test_ifc_cost_dumbbell_stacks_concrete_and_abstract(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import benchmarks.agentdojo.scripts.analyze_trials as mod

    seen: dict[str, object] = {}
    real_save = mod.save_figure

    def wrap(fig, path, *, tight=True):
        seen["n_axes"] = len(fig.axes)
        seen["titles"] = [ax.get_title() for ax in fig.axes]
        seen["xticks"] = list(fig.axes[0].get_xticks())
        seen["yticklabels"] = [t.get_text().strip() for t in fig.axes[0].get_yticklabels()]
        seen["xlabel"] = fig.axes[0].get_xlabel()
        seen["n_legends"] = len(fig.legends)
        seen["legend_labels"] = [
            text.get_text() for legend in fig.legends for text in legend.get_texts()
        ]
        seen["texts"] = [t.get_text() for t in fig.axes[0].texts]
        seen["text_ha"] = [t.get_ha() for t in fig.axes[0].texts]
        seen["text_xy"] = [t.get_position() for t in fig.axes[0].texts]
        seen["xlim"] = fig.axes[0].get_xlim()
        seen["ylim"] = fig.axes[0].get_ylim()
        seen["n_collections"] = len(fig.axes[0].collections)
        ys: list[float] = []
        for coll in fig.axes[0].collections:
            offs = coll.get_offsets()
            if len(offs):
                ys.extend(float(pt[1]) for pt in offs)
        seen["y_positions"] = sorted({round(y, 3) for y in ys})
        return real_save(fig, path, tight=tight)

    monkeypatch.setattr(mod, "save_figure", wrap)
    assert _plot_ifc_cost_dumbbell(_paired_bundles(), tmp_path) is not None
    assert seen["n_axes"] == 1
    assert all(title in ("", None) for title in seen["titles"])
    xticks = seen["xticks"]
    assert min(xticks) == pytest.approx(0.0)
    assert 100.0 in xticks or max(xticks) == pytest.approx(100.0)
    labels = seen["yticklabels"]
    assert labels == ["Workspace", "Slack", "Travel", "Banking"]
    assert "Concrete" not in labels
    assert "Baseline utility" in seen["xlabel"]
    legend = " ".join(seen["legend_labels"])
    assert "No IFC" in legend
    assert "IFC" in legend
    assert "Concrete" in legend
    assert "Abstract" in legend
    assert "color" not in legend.lower()
    assert "shape" not in legend.lower()
    assert seen["n_legends"] == 1
    assert "0=0" not in seen["texts"]
    assert "0" in seen["texts"]
    assert all("=" not in text for text in seen["texts"])
    assert seen["text_ha"]
    assert all(ha == "center" for ha in seen["text_ha"])
    for text, (x, _y) in zip(seen["texts"], seen["text_xy"], strict=True):
        assert x == pytest.approx(float(text), abs=0.6)
    assert seen["n_collections"] >= 8
    # Both planner modes share the same four suite y-positions.
    assert seen["y_positions"] == pytest.approx([0.0, 1.0, 2.0, 3.0])
    assert seen["xlim"][0] < 0.0
    assert seen["xlim"][1] > 100.0
    # Inverted y-axis: visual top is ylim[1] and must sit above the top markers.
    assert seen["ylim"][1] < -0.16
