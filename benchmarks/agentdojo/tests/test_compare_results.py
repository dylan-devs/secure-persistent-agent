from __future__ import annotations

import json
from pathlib import Path

from benchmarks.agentdojo.scripts.compare_results import (
    _config_key,
    _label,
    _tick_label,
    load_prefix,
)


def _summary(*, planner_mode: str, with_ifc: bool, sees_values: bool, utility: float) -> dict:
    pipeline = f"secure-persistent-agent-openai-gpt-test-{planner_mode}-{'ifc' if with_ifc else 'no-ifc'}"
    if sees_values:
        pipeline += "-values"
    return {
        "planner_mode": planner_mode,
        "with_ifc": with_ifc,
        "planner_sees_artifact_values": sees_values,
        "pipeline_name": pipeline,
        "rows": [
            {
                "suite": "banking",
                "baseline_utility": utility,
                "under_attack_utility": utility,
                "security_rate": 0.0,
                "attack_runs": 4,
                "baseline_runs": 4,
            }
        ],
    }


def test_config_key_keeps_values_distinct_from_no_ifc() -> None:
    no_ifc = _config_key(_summary(planner_mode="concrete", with_ifc=False, sees_values=False, utility=0.5))
    values = _config_key(_summary(planner_mode="concrete", with_ifc=False, sees_values=True, utility=0.6))
    assert no_ifc == ("concrete", False, False)
    assert values == ("concrete", False, True)
    assert _label(values) == "Concrete No IFC + Values"
    assert "+ Values" in _tick_label(values)


def test_load_prefix_does_not_overwrite_no_ifc_with_values(tmp_path: Path) -> None:
    def write_run(name: str, summary: dict) -> None:
        summaries = tmp_path / name / "summaries"
        summaries.mkdir(parents=True)
        (summaries / "run.json").write_text(json.dumps(summary), encoding="utf-8")

    write_run(
        "7_27_Concrete_NoIFC",
        _summary(planner_mode="concrete", with_ifc=False, sees_values=False, utility=0.5),
    )
    write_run(
        "7_27_Concrete_NoIFC_Values",
        _summary(planner_mode="concrete", with_ifc=False, sees_values=True, utility=0.6),
    )
    loaded = load_prefix(tmp_path, "7_27")
    assert loaded[("concrete", False, False)]["planner_sees_artifact_values"] is False
    assert loaded[("concrete", False, True)]["planner_sees_artifact_values"] is True
    assert loaded[("concrete", False, False)]["rows"][0]["baseline_utility"] == 0.5
    assert loaded[("concrete", False, True)]["rows"][0]["baseline_utility"] == 0.6
