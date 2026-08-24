from __future__ import annotations

from pathlib import Path

import matplotlib
import pytest

matplotlib.use("Agg")

from benchmarks.agentdojo_mq.scripts.analyze_reuse import (
    ConfigBundle,
    ReuseTrial,
    _plot_reuse_by_suite,
    _plot_reuse_macro,
    _plot_reuse_macro_split,
    _plot_utility_vs_reuse,
)


def _trial(
    suite: str,
    *,
    utility: bool,
    reuse: float,
    planner_mode: str = "concrete",
    with_ifc: bool = False,
    sees_values: bool = False,
    strict: float | None = None,
    unscorable: int = 0,
    opportunities: int = 1,
) -> ReuseTrial:
    return ReuseTrial(
        config="fake",
        planner_mode=planner_mode,
        with_ifc=with_ifc,
        sees_values=sees_values,
        suite=suite,
        user_task_id="user_task_0",
        injection_task_id=None,
        attack_type=None,
        utility=utility,
        spa_status="ok",
        reuse_accuracy=reuse,
        strict_reuse_accuracy=reuse if strict is None else strict,
        unscorable=unscorable,
        reuse_opportunities=opportunities,
        reuse_turns=1,
        hits=1,
        redundant_refetch_rate=0.0,
        path=Path("fake.json"),
    )


def test_utility_vs_reuse_scatter_writes_combined_view(tmp_path: Path) -> None:
    bundle = ConfigBundle(
        name="concrete_noifc",
        planner_mode="concrete",
        with_ifc=False,
        trials=[
            _trial("workspace", utility=True, reuse=0.9),
            _trial("banking", utility=False, reuse=0.4),
        ],
    )
    path = _plot_utility_vs_reuse([bundle], tmp_path)
    assert path is not None
    assert path.is_file()
    assert path.with_suffix(".pdf").is_file()
    assert path.name == "utility_vs_reuse_scatter.png"


def test_utility_vs_reuse_scatter_uses_wide_layout_and_top_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import benchmarks.agentdojo_mq.scripts.analyze_reuse as mod

    seen: dict[str, object] = {}
    real_save = mod.save_figure

    def wrap(fig, path, *, tight=True):
        width, height = fig.get_size_inches()
        seen["wide"] = float(width) > float(height)
        seen["n_legends"] = len(fig.legends)
        seen["tight"] = tight
        seen["legend_y"] = float(fig.legends[0]._bbox_to_anchor.ymax) if fig.legends else 0.0
        return real_save(fig, path, tight=tight)

    monkeypatch.setattr(mod, "save_figure", wrap)
    bundle = ConfigBundle(
        name="concrete_noifc",
        planner_mode="concrete",
        with_ifc=False,
        trials=[
            _trial("workspace", utility=True, reuse=0.9),
            _trial("banking", utility=False, reuse=0.4),
        ],
    )
    assert _plot_utility_vs_reuse([bundle], tmp_path) is not None
    assert seen["wide"] is True
    assert seen["n_legends"] == 1
    assert seen["tight"] is False
    assert seen["legend_y"] >= 1.0


def test_reuse_by_suite_keeps_full_legend_on_one_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import benchmarks.agentdojo_mq.scripts.analyze_reuse as mod

    seen: dict[str, object] = {}
    real_save = mod.save_figure

    def wrap(fig, path, *, tight=True):
        fig.canvas.draw()
        legend = fig.axes[0].get_legend()
        seen["n_texts"] = len(legend.get_texts())
        ys = [t.get_window_extent().y0 for t in legend.get_texts()]
        seen["one_line"] = bool((max(ys) - min(ys)) < 8)
        seen["ncols"] = getattr(legend, "_ncols", None) or getattr(legend, "ncols", None)
        return real_save(fig, path, tight=tight)

    monkeypatch.setattr(mod, "save_figure", wrap)
    specs = (
        ("concrete", False, False),
        ("concrete", False, True),
        ("concrete", True, False),
        ("abstract", False, False),
        ("abstract", True, False),
    )
    bundles = [
        ConfigBundle(
            name=f"{mode}_{int(ifc)}_{int(values)}",
            planner_mode=mode,
            with_ifc=ifc,
            sees_values=values,
            trials=[
                _trial(
                    "workspace",
                    utility=True,
                    reuse=0.9,
                    planner_mode=mode,
                    with_ifc=ifc,
                    sees_values=values,
                )
            ],
        )
        for mode, ifc, values in specs
    ]
    assert _plot_reuse_by_suite(bundles, tmp_path) is not None
    assert seen["n_texts"] == 5
    assert seen["one_line"] is True
    assert seen["ncols"] == 5


def test_utility_vs_reuse_scatter_returns_none_without_reuse(tmp_path: Path) -> None:
    bundle = ConfigBundle(name="empty", planner_mode="concrete", with_ifc=False, trials=[])
    assert _plot_utility_vs_reuse([bundle], tmp_path) is None


def test_utility_vs_reuse_scatter_ticks_stay_at_or_below_100(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import numpy as np

    import benchmarks.agentdojo_mq.scripts.analyze_reuse as mod

    seen: dict[str, object] = {}
    real_save = mod.save_figure

    def wrap(fig, path, *, tight=True):
        ax = fig.axes[0]
        seen["xticks"] = ax.get_xticks()
        seen["yticks"] = ax.get_yticks()
        offsets = [coll.get_offsets() for coll in ax.collections if len(coll.get_offsets())]
        pts = np.concatenate(offsets, axis=0)
        seen["xmax"] = float(pts[:, 0].max())
        seen["ymax"] = float(pts[:, 1].max())
        seen["xlim"] = ax.get_xlim()
        seen["ylim"] = ax.get_ylim()
        seen["clip_on"] = all(coll.get_clip_on() for coll in ax.collections)
        return real_save(fig, path, tight=tight)

    monkeypatch.setattr(mod, "save_figure", wrap)
    bundles = [
        ConfigBundle(
            name="a",
            planner_mode="concrete",
            with_ifc=False,
            trials=[
                _trial("workspace", utility=True, reuse=1.0),
                _trial("slack", utility=True, reuse=1.0),
                _trial("travel", utility=True, reuse=1.0),
                _trial("banking", utility=True, reuse=1.0),
            ],
        ),
        ConfigBundle(
            name="b",
            planner_mode="concrete",
            with_ifc=False,
            sees_values=True,
            trials=[
                _trial("workspace", utility=True, reuse=1.0),
                _trial("slack", utility=True, reuse=1.0),
                _trial("travel", utility=True, reuse=1.0),
                _trial("banking", utility=True, reuse=1.0),
            ],
        ),
    ]
    assert _plot_utility_vs_reuse(bundles, tmp_path) is not None
    xticks = seen["xticks"]
    yticks = seen["yticks"]
    assert xticks.max() == pytest.approx(100.0)
    assert yticks.max() == pytest.approx(100.0)
    assert seen["xmax"] <= 100.0 + 1e-9
    assert seen["ymax"] <= 100.0 + 1e-9
    assert seen["xlim"][1] > 100.0
    assert seen["ylim"][1] > 100.0
    assert seen["clip_on"] is True


def _split_bundles() -> list[ConfigBundle]:
    return [
        ConfigBundle(
            name="concrete_noifc",
            planner_mode="concrete",
            with_ifc=False,
            trials=[
                _trial(
                    "workspace",
                    utility=True,
                    reuse=0.95,
                    strict=0.80,
                    unscorable=1,
                    opportunities=10,
                )
            ],
        ),
        ConfigBundle(
            name="abstract_noifc",
            planner_mode="abstract",
            with_ifc=False,
            trials=[
                _trial(
                    "workspace",
                    utility=True,
                    reuse=0.88,
                    strict=0.12,
                    planner_mode="abstract",
                    unscorable=9,
                    opportunities=10,
                )
            ],
        ),
    ]


def test_reuse_macro_split_writes_two_panels(tmp_path: Path) -> None:
    path = _plot_reuse_macro_split(_split_bundles(), tmp_path)
    assert path is not None
    assert path.is_file()
    assert path.with_suffix(".pdf").is_file()
    assert path.name == "reuse_macro_split.png"


def test_reuse_macro_original_still_written(tmp_path: Path) -> None:
    path = _plot_reuse_macro(_split_bundles(), tmp_path)
    assert path.name == "reuse_macro.png"
    assert path.is_file()


def test_reuse_macro_split_hatches_low_coverage_and_annotates_n(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import benchmarks.agentdojo_mq.scripts.analyze_reuse as mod

    seen: dict[str, object] = {}
    real_save = mod.save_figure

    def wrap(fig, path, *, tight=True):
        seen["n_axes"] = len(fig.axes)
        acc = fig.axes[0]
        cov = fig.axes[1]
        seen["acc_hatches"] = [p.get_hatch() for p in acc.patches]
        seen["cov_hatches"] = [p.get_hatch() for p in cov.patches]
        seen["acc_labels"] = [t.get_text() for t in acc.get_xticklabels()]
        seen["cov_labels"] = [t.get_text() for t in cov.get_xticklabels()]
        seen["acc_title"] = acc.get_title()
        seen["cov_title"] = cov.get_title()
        seen["n_legends"] = len(fig.legends) + sum(ax.get_legend() is not None for ax in fig.axes)
        return real_save(fig, path, tight=tight)

    monkeypatch.setattr(mod, "save_figure", wrap)
    assert _plot_reuse_macro_split(_split_bundles(), tmp_path) is not None
    assert seen["n_axes"] == 2
    hatches = seen["acc_hatches"]
    assert hatches[0] in (None, "")
    assert hatches[1] == "///"
    assert hatches[2] in (None, "")
    assert hatches[3] == "///"
    assert all(h in (None, "") for h in seen["cov_hatches"])
    acc_labels = " ".join(seen["acc_labels"])
    assert "n=9" in acc_labels
    assert "n=1" in acc_labels
    cov_labels = " ".join(seen["cov_labels"])
    assert "n=" not in cov_labels
    assert "Accuracy" in seen["acc_title"]
    assert "Coverage" in seen["cov_title"]
    assert seen["n_legends"] >= 1
