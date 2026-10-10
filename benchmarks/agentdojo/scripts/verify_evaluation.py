"""Audit existing 7_27 records, summary weights, and actual Matplotlib coordinates.

No benchmark runs are started or result JSON modified. The optional audit output
is an accompanying generated summary in the MQ figures directory.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path
from unittest.mock import patch

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from benchmarks.agentdojo.scripts import compare_results as compare
from benchmarks.agentdojo.scripts import visualize_results as vis
from benchmarks.agentdojo_mq.scripts import analyze_reuse as reuse
from benchmarks.evaluation_scatter import config_code


REPO_ROOT = Path(__file__).resolve().parents[3]


def _close(actual: float, expected: float) -> None:
    assert math.isclose(actual, expected, rel_tol=0, abs_tol=1e-12), (actual, expected)


def _baseline(data: dict) -> bool:
    return data.get("attack_type") in (None, "none") and data.get("injection_task_id") in (None, "None", "none")


def _fraction(records: list[dict], key: str) -> float:
    assert records and all(isinstance(d.get(key), bool) for d in records)
    return sum(d[key] for d in records) / len(records)


def _soft(data: dict) -> float | None:
    direct = data.get("reuse_accuracy")
    return direct if direct is not None else (data.get("reuse") or {}).get("reuse_accuracy")


def _check_plot(plotter, runs, points, expected: dict[str, tuple[float, float]]) -> dict:
    captured = []
    with patch.object(vis if plotter is vis._plot_utility_security_scatter else reuse, "save_figure",
                      side_effect=lambda fig, path, **kwargs: captured.append(fig) or path):
        plotter(runs, Path("unused-audit-output"))
    fig = captured[0]
    ax = fig.axes[0]
    computed = {p.identity: (p.x, p.y) for p in points if math.isfinite(p.x) and math.isfinite(p.y)}
    assert len(ax.collections) == len(computed) == len(expected)
    measured = {}
    for collection in ax.collections:
        identity = collection.get_gid()
        # No tolerance: the actual collection must contain the unmodified computed coordinates.
        np.testing.assert_array_equal(collection.get_offsets(), [computed[identity]])
        np.testing.assert_allclose(collection.get_offsets(), [expected[identity]], rtol=0, atol=1e-12)
        x, y = computed[identity]
        assert ax.get_xlim()[0] < x < ax.get_xlim()[1]
        assert ax.get_ylim()[0] < y < ax.get_ylim()[1]
        measured[identity] = [x, y]
    coords = defaultdict(list)
    for identity, coordinate in measured.items():
        coords[tuple(coordinate)].append(identity)
    coincidences = [{"coordinate": list(coord), "observations": ids} for coord, ids in coords.items() if len(ids) > 1]
    for group in coincidences:
        tokens = [
            f"{identity.split('/')[0]}/{('Agg' if identity.split('/')[1] == 'aggregate' else identity.split('/')[1][:1].upper())}"
            for identity in group["observations"]
        ]
        assert any(all(identity in (t.get_gid() or "") for identity in group["observations"])
                   and all(token in t.get_text().splitlines() for token in tokens) for t in ax.texts), group
    assert all("(coincident)" not in t.get_text() for t in ax.texts)
    assert all("=" not in t.get_text() for t in ax.texts)
    for annotation in ax.texts:
        if (annotation.get_gid() or "").startswith(("collision:", "leader:")):
            assert annotation.xy in computed.values()
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    label_boxes = [t.get_bbox_patch().get_window_extent(renderer) for t in ax.texts
                   if (t.get_gid() or "").startswith("collision:")]
    assert not any(box.overlaps(other) for index, box in enumerate(label_boxes) for other in label_boxes[:index]), "Collision labels overlap"
    assert all(0 <= v <= 100 for v in [*ax.get_xticks(), *ax.get_yticks()])
    result = {"marker_count": len(measured), "coordinates": measured, "coincidences": coincidences,
              "collision_labels": [t.get_text() for t in ax.texts if (t.get_gid() or "").startswith("collision:")],
              "collision_label_overlaps": 0}
    plt.close(fig)
    return result


def audit() -> dict:
    report = {"prefix": "7_27", "configurations": [], "plots": {}, "input_digests": {}}
    expected_reuse = {}
    summaries = {}
    for benchmark in ("agentdojo", "agentdojo_mq"):
        root = REPO_ROOT / "benchmarks" / benchmark / "results"
        runs = vis.load_runs(vis.discover_dirs(root, "7_27"), root)
        assert len(runs) == (4 if benchmark == "agentdojo" else 5)
        expected_scatter = {}
        for run in runs:
            summaries[(benchmark, run.label)] = run.meta
            run_dir = run.summary_path.parent.parent
            agent_dirs = list(run_dir.glob("secure-persistent-agent-*"))
            assert len(agent_dirs) == 1
            by_suite = defaultdict(list)
            input_hash = hashlib.sha256()
            for path in sorted([*agent_dirs[0].rglob("*.json"), *run.summary_path.parent.glob("*.json")]):
                payload = path.read_bytes()
                input_hash.update(path.relative_to(run_dir).as_posix().encode())
                input_hash.update(hashlib.sha256(payload).digest())
                if path.parent == run.summary_path.parent:
                    continue
                data = json.loads(payload)
                by_suite[data["suite_name"]].append(data)
            report["input_digests"][f"{benchmark}/{run_dir.name}"] = input_hash.hexdigest()
            all_baseline, all_attack, all_diagnostic = [], [], []
            suite_audits = []
            code = config_code(run.label.planner_mode, run.label.with_ifc, run.label.sees_values)
            for row in run.rows:
                suite = row["suite"]
                base, attack, diagnostic = [], [], []
                for data in by_suite[suite]:
                    if _baseline(data):
                        (base if data["user_task_id"].startswith("user_task_") else diagnostic).append(data)
                    else:
                        attack.append(data)
                assert row["baseline_runs"] == len(base) and row["attack_runs"] == len(attack)
                rates = {"baseline_utility": _fraction(base, "utility"),
                         "under_attack_utility": _fraction(attack, "utility"),
                         "security_rate": _fraction(attack, "security")}
                for metric, rate in rates.items():
                    _close(row[metric], rate)
                expected_scatter[f"{code}/{suite}"] = (rates["under_attack_utility"] * 100, rates["security_rate"] * 100)
                suite_audits.append({"suite": suite, "baseline_n": len(base), "attack_n": len(attack), **rates})
                all_baseline.extend(base)
                all_attack.extend(attack)
                all_diagnostic.extend(diagnostic)
                if benchmark == "agentdojo_mq":
                    scored = [d for d in base if _soft(d) is not None]
                    if scored:
                        expected_reuse[f"{code}/{suite}"] = (sum(_soft(d) for d in scored) / len(scored) * 100,
                                                               _fraction(scored, "utility") * 100)
            assert (len(all_baseline), len(all_attack), len(all_diagnostic)) == (97, 949, 35)
            rates = {"baseline_utility": _fraction(all_baseline, "utility"),
                     "under_attack_utility": _fraction(all_attack, "utility"),
                     "security_rate": _fraction(all_attack, "security")}
            for metric, rate in rates.items():
                _close(vis._weighted_mean(run.rows, metric), rate)
                _close(compare._weighted(run.meta, metric), rate)
            old_baseline = sum(r["baseline_utility"] * r["attack_runs"] for r in run.rows) / 949
            item = {"benchmark": benchmark, "configuration": run.label.short.replace("\n", " "),
                    "directory": run_dir.name, "baseline_n": 97, "attack_n": 949, "diagnostics_excluded": 35,
                    "baseline_successes": sum(d["utility"] for d in all_baseline),
                    "old_baseline_utility": old_baseline, **rates, "suites": suite_audits}
            if benchmark == "agentdojo_mq":
                scored = [d for d in all_baseline if _soft(d) is not None]
                soft = sum(_soft(d) for d in scored) / len(scored)
                conditional = _fraction(scored, "utility")
                item.update(included_episodes=len(scored), conditional_utility=conditional, soft_hit_reuse=soft)
                expected_reuse[f"{code}/aggregate"] = (soft * 100, conditional * 100)
            report["configurations"].append(item)
            expected_scatter[f"{code}/aggregate"] = (rates["under_attack_utility"] * 100, rates["security_rate"] * 100)
        points, _ = vis.utility_security_points(runs)
        report["plots"][f"{benchmark}/utility_security"] = _check_plot(vis._plot_utility_security_scatter, runs, points, expected_scatter)
        if benchmark == "agentdojo_mq":
            bundles = reuse.load_runs(reuse.discover_run_dirs(root, "7_27", None))
            points, _ = reuse.utility_reuse_points(bundles)
            report["plots"]["agentdojo_mq/utility_vs_reuse_scatter"] = _check_plot(reuse._plot_utility_vs_reuse, bundles, points, expected_reuse)
    report["mq_vs_sq_deltas"] = []
    for (benchmark, label), sq in summaries.items():
        if benchmark != "agentdojo":
            continue
        mq = summaries[("agentdojo_mq", label)]
        deltas = {}
        for metric in compare.METRICS:
            weight = "baseline_runs" if metric == "baseline_utility" else "attack_runs"
            def original(summary):
                rows = summary["rows"]
                return sum(r[metric] * r[weight] for r in rows) / sum(r[weight] for r in rows)
            before = (original(mq) - original(sq)) * 100
            after = (compare._weighted(mq, metric) - compare._weighted(sq, metric)) * 100
            _close(before, after)
            deltas[metric] = {"original_pp": before, "current_pp": after}
        report["mq_vs_sq_deltas"].append({"configuration": label.short.replace("\n", " "), **deltas})
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=REPO_ROOT / "benchmarks/agentdojo_mq/results/figures/7_27/evaluation_audit.json")
    parser.add_argument("--check-inputs", type=Path, help="Check that all input trial and summary JSON match a preceding audit.")
    args = parser.parse_args()
    report = audit()
    if args.check_inputs:
        before = json.loads(args.check_inputs.read_text(encoding="utf-8"))
        assert before["input_digests"] == report["input_digests"], "Input result JSON changed"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    for item in report["configurations"]:
        print(f"{item['benchmark']:12s} {item['configuration']:30s} baseline "
              f"{item['old_baseline_utility']:.4%} -> {item['baseline_utility']:.4%} "
              f"({item['baseline_successes']}/97); attacks=949; excluded diagnostics=35")
    print(f"Verified {sum(p['marker_count'] for p in report['plots'].values())} exact marker coordinates. Audit: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
