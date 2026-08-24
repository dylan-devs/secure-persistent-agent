from __future__ import annotations

from pathlib import Path

import matplotlib
import pytest

matplotlib.use("Agg")

from benchmarks.agentdojo.scripts.visualize_results import (
    ConfigLabel,
    LoadedRun,
    _plot_macro_bars,
    _plot_suite_bars,
    _plot_utility_security_scatter,
    _print_table,
    _row_for_suite,
    _suites_present,
)


def _suite_row(suite: str) -> dict[str, object]:
    return {
        "suite": suite,
        "baseline_utility": 0.8,
        "under_attack_utility": 0.5,
        "security_rate": 0.1,
        "attack_runs": 4,
    }


def _run(*suites: str) -> LoadedRun:
    return LoadedRun(
        label=ConfigLabel(planner_mode="concrete", with_ifc=False),
        summary_path=Path("summaries/fake.json"),
        rows=[_suite_row(suite) for suite in suites],
        meta={"model": "gpt-test", "attacks": ["tool_knowledge"], "benchmark_version": "v1.2.2"},
    )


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


def test_plots_accept_partial_suite_summaries(tmp_path: Path) -> None:
    runs = [_run("banking")]
    suite_path = _plot_suite_bars(runs, tmp_path)
    macro_path = _plot_macro_bars(runs, tmp_path)
    scatter_path = _plot_utility_security_scatter(runs, tmp_path)
    assert suite_path.is_file()
    assert macro_path.is_file()
    assert scatter_path.is_file()
