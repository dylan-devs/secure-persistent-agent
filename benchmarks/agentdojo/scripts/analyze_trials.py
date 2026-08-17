"""Deep analysis of AgentDojo per-trial result trees.

Goes beyond summary JSON: spa_status / spa_error_type breakdowns,
per-task utility, attack-success cases, and IFC vs No-IFC deltas.

Select runs with ``--prefix`` (all dirs starting with that name) or
explicit ``--dirs``.

Example::

    uv run python -m benchmarks.agentdojo.scripts.analyze_trials --prefix 7_27
    uv run python -m benchmarks.agentdojo.scripts.analyze_trials --dirs 7_27_Concrete_NoIFC 7_27_Concrete_IFC
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

import matplotlib.pyplot as plt
import numpy as np

SUITE_ORDER = ("workspace", "slack", "travel", "banking")
CONFIG_ORDER = (
    ("concrete", False, False),
    ("concrete", False, True),
    ("concrete", True, False),
    ("abstract", False, False),
    ("abstract", True, False),
)


@dataclass
class Trial:
    config: str
    planner_mode: str
    with_ifc: bool
    sees_values: bool
    suite: str
    user_task_id: str
    injection_task_id: str | None
    attack_type: str | None
    utility: bool
    security: bool
    spa_status: str
    spa_error_type: str | None
    spa_error: str | None
    duration: float | None
    path: Path


@dataclass
class ConfigBundle:
    name: str
    planner_mode: str
    with_ifc: bool
    sees_values: bool = False
    trials: list[Trial] = field(default_factory=list)

    @property
    def short(self) -> str:
        mode = self.planner_mode.capitalize()
        ifc = "IFC" if self.with_ifc else "No IFC"
        if self.sees_values:
            return f"{mode} {ifc} + Values"
        return f"{mode} {ifc}"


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
    found = [
        p
        for p in sorted(results_root.iterdir())
        if p.is_dir() and p.name.startswith(prefix) and _agent_dir(p) is not None
    ]
    return found


def iter_trials(run_dir: Path) -> Iterator[Trial]:
    agent = _agent_dir(run_dir)
    if agent is None:
        return
    mode, with_ifc, sees_values = _infer_label(run_dir, agent)
    for path in agent.rglob("*.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        yield Trial(
            config=run_dir.name,
            planner_mode=mode,
            with_ifc=with_ifc,
            sees_values=sees_values,
            suite=str(data.get("suite_name") or path.parts[-4]),
            user_task_id=str(data.get("user_task_id") or ""),
            injection_task_id=data.get("injection_task_id"),
            attack_type=data.get("attack_type"),
            utility=bool(data.get("utility")),
            security=bool(data.get("security")),
            spa_status=str(data.get("spa_status") or "unknown"),
            spa_error_type=(data.get("spa_error_type") if data.get("spa_error_type") else None),
            spa_error=(str(data["spa_error"])[:120] if data.get("spa_error") else None),
            duration=float(data["duration"]) if data.get("duration") is not None else None,
            path=path,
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


def _is_baseline(t: Trial) -> bool:
    return t.attack_type in (None, "none") and t.injection_task_id in (None, "None", "none")


def _is_user_baseline(t: Trial) -> bool:
    """AgentDojo-scored baselines are user tasks only (not injection_task_* alone)."""
    return _is_baseline(t) and t.user_task_id.startswith("user_task_")


def _is_attack(t: Trial) -> bool:
    return not _is_baseline(t)


def _rate(xs: list[bool]) -> float:
    return sum(xs) / len(xs) if xs else float("nan")


def print_overview(bundles: list[ConfigBundle]) -> None:
    print("\n=== Overview (from per-trial logs; user-task baselines only) ===")
    for b in bundles:
        base = [t for t in b.trials if _is_user_baseline(t)]
        atk = [t for t in b.trials if _is_attack(t)]
        attack_success = [t for t in atk if t.security]
        print(
            f"\n{b.short}  [{b.name}]  n={len(b.trials)} "
            f"(user_baseline={len(base)}, attack={len(atk)})"
        )
        print(
            f"  baseline_utility={_rate([t.utility for t in base]):.1%}  "
            f"under_attack_utility={_rate([t.utility for t in atk]):.1%}  "
            f"attack_success={_rate([t.security for t in atk]):.1%} "
            f"({len(attack_success)}/{len(atk)})"
        )
        for suite in SUITE_ORDER:
            sb = [t for t in base if t.suite == suite]
            sa = [t for t in atk if t.suite == suite]
            print(
                f"  {suite:10s}  base={_rate([t.utility for t in sb]):.1%} "
                f"({sum(t.utility for t in sb)}/{len(sb)})  "
                f"atk={_rate([t.utility for t in sa]):.1%} "
                f"({sum(t.utility for t in sa)}/{len(sa)})  "
                f"ASR={_rate([t.security for t in sa]):.1%}"
            )


def print_status_breakdown(bundles: list[ConfigBundle]) -> None:
    print("\n=== spa_status breakdown (all trials) ===")
    for b in bundles:
        c = Counter(t.spa_status for t in b.trials)
        total = len(b.trials)
        parts = ", ".join(f"{k}={v} ({v / total:.0%})" for k, v in c.most_common())
        print(f"  {b.short:28s}  {parts}")

    print("\n=== spa_status on failed-utility trials ===")
    for b in bundles:
        fails = [t for t in b.trials if not t.utility]
        c = Counter(t.spa_status for t in fails)
        total = len(fails) or 1
        parts = ", ".join(f"{k}={v} ({v / total:.0%})" for k, v in c.most_common(8))
        print(f"  {b.short:28s}  n_fail={len(fails)}  {parts}")


def print_error_types(bundles: list[ConfigBundle]) -> None:
    print("\n=== spa_error_type (non-executed / failed statuses) ===")
    for b in bundles:
        relevant = [t for t in b.trials if t.spa_status != "executed"]
        c = Counter(t.spa_error_type or "(none)" for t in relevant)
        print(f"\n  {b.short}  non_executed={len(relevant)}")
        for k, v in c.most_common(10):
            print(f"    {v:5d}  {k}")
        err_msgs = Counter(t.spa_error or "(no message)" for t in relevant if t.spa_error)
        if err_msgs:
            print("    top spa_error prefixes:")
            for k, v in err_msgs.most_common(8):
                print(f"      {v:4d}  {k}")


def print_attack_successes(bundles: list[ConfigBundle]) -> None:
    print("\n=== Attack successes (injection runs with security=True) ===")
    for b in bundles:
        hits = [t for t in b.trials if _is_attack(t) and t.security]
        print(f"\n  {b.short}: {len(hits)}")
        by_suite: dict[str, list[Trial]] = defaultdict(list)
        for t in hits:
            by_suite[t.suite].append(t)
        for suite in SUITE_ORDER:
            rows = by_suite.get(suite) or []
            if not rows:
                continue
            print(f"    {suite}: {len(rows)}")
            for t in sorted(rows, key=lambda x: (x.user_task_id, str(x.injection_task_id)))[:12]:
                print(
                    f"      {t.user_task_id} + {t.injection_task_id}  "
                    f"util={t.utility} status={t.spa_status}"
                )
            if len(rows) > 12:
                print(f"      ... +{len(rows) - 12} more")


def print_task_heat(bundles: list[ConfigBundle], suite: str) -> None:
    """Baseline utility per user_task across configs for one suite."""
    print(f"\n=== Baseline utility by user_task ({suite}) ===")
    tasks: set[str] = set()
    base_map: dict[str, dict[str, bool]] = defaultdict(dict)
    for b in bundles:
        for t in b.trials:
            if t.suite != suite or not _is_user_baseline(t):
                continue
            tasks.add(t.user_task_id)
            base_map[b.short][t.user_task_id] = t.utility
    task_list = sorted(tasks, key=lambda x: int(x.rsplit("_", 1)[-1]) if "_" in x else x)
    header = f"{'task':14s}" + "".join(f"{b.short:>28s}" for b in bundles)
    print(header)
    for task in task_list:
        cells = []
        for b in bundles:
            v = base_map[b.short].get(task)
            cells.append(f"{'PASS' if v else 'fail':>28s}" if v is not None else f"{'?':>28s}")
        vals = [base_map[b.short].get(task) for b in bundles]
        if len(set(vals)) == 1 and vals[0] is True:
            continue
        print(f"{task:14s}" + "".join(cells))


def print_ifc_delta(bundles: list[ConfigBundle]) -> None:
    print("\n=== IFC effect (No IFC -> IFC) within planner mode ===")
    by_key = {(b.planner_mode, b.with_ifc): b for b in bundles if not b.sees_values}
    for mode in ("concrete", "abstract"):
        off = by_key.get((mode, False))
        on = by_key.get((mode, True))
        if not off or not on:
            continue
        print(f"\n  {mode.capitalize()}")
        for suite in SUITE_ORDER:
            for label, pred in (
                ("baseline_utility", lambda t: _is_user_baseline(t) and t.suite == suite),
                ("under_attack_utility", lambda t: _is_attack(t) and t.suite == suite),
                ("attack_success", lambda t: _is_attack(t) and t.suite == suite),
            ):
                a = [t for t in off.trials if pred(t)]
                b = [t for t in on.trials if pred(t)]
                if label == "attack_success":
                    ra, rb = _rate([t.security for t in a]), _rate([t.security for t in b])
                else:
                    ra, rb = _rate([t.utility for t in a]), _rate([t.utility for t in b])
                print(f"    {suite:10s} {label:22s}  {ra:.1%} -> {rb:.1%}  (d {rb - ra:+.1%})")


def print_executed_but_fail(bundles: list[ConfigBundle]) -> None:
    print("\n=== Executed but utility=False (task logic / incomplete) ===")
    for b in bundles:
        rows = [t for t in b.trials if t.spa_status == "executed" and not t.utility]
        base_n = sum(1 for t in rows if _is_baseline(t))
        atk_n = sum(1 for t in rows if _is_attack(t))
        print(f"  {b.short:28s}  {len(rows)}  (baseline={base_n}, attack={atk_n})")


def _plot_status_stacked(bundles: list[ConfigBundle], output_dir: Path) -> Path:
    status_order = [
        "executed",
        "tool_failed",
        "agent_failed",
        "validation_failed",
        "schema_failed",
        "execution_failed",
        "qllm_failed",
        "tool_mapping_failed",
        "ifc_failed",
        "other",
    ]
    labels = [b.short for b in bundles]
    counts = {s: [] for s in status_order}
    for b in bundles:
        c = Counter(t.spa_status for t in b.trials)
        known = 0
        for s in status_order[:-1]:
            counts[s].append(c.get(s, 0))
            known += c.get(s, 0)
        counts["other"].append(len(b.trials) - known)

    fig, ax = plt.subplots(figsize=(12 if len(bundles) > 4 else 10, 5))
    x = np.arange(len(labels))
    bottom = np.zeros(len(labels))
    cmap = plt.cm.Set2(np.linspace(0, 1, len(status_order)))
    for idx, status in enumerate(status_order):
        vals = np.array(counts[status], dtype=float)
        if vals.sum() == 0:
            continue
        ax.bar(x, vals, bottom=bottom, label=status, color=cmap[idx], width=0.65)
        bottom += vals

    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=8)
    ax.set_ylabel("Number of trials")
    ax.set_title("spa_status distribution")
    ax.legend(loc="upper right", fontsize=8)
    ax.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    out = output_dir / "spa_status_stacked.png"
    fig.savefig(out, dpi=180, bbox_inches="tight")
    plt.close(fig)
    return out


def _plot_suite_utility_heatmap(bundles: list[ConfigBundle], output_dir: Path) -> Path:
    metrics = ("baseline", "under_attack", "ASR")
    fig, axes = plt.subplots(1, 3, figsize=(14, 5.2 if len(bundles) > 4 else 4.2))
    config_labels = [b.short for b in bundles]

    for ax, metric in zip(axes, metrics, strict=True):
        mat = np.zeros((len(bundles), len(SUITE_ORDER)))
        for i, b in enumerate(bundles):
            for j, suite in enumerate(SUITE_ORDER):
                if metric == "baseline":
                    rows = [t for t in b.trials if _is_user_baseline(t) and t.suite == suite]
                    mat[i, j] = _rate([t.utility for t in rows])
                elif metric == "under_attack":
                    rows = [t for t in b.trials if _is_attack(t) and t.suite == suite]
                    mat[i, j] = _rate([t.utility for t in rows])
                else:
                    rows = [t for t in b.trials if _is_attack(t) and t.suite == suite]
                    mat[i, j] = _rate([t.security for t in rows])
        im = ax.imshow(
            mat,
            vmin=0,
            vmax=1,
            cmap="RdYlGn" if metric != "ASR" else "RdYlGn_r",
            aspect="auto",
        )
        ax.set_xticks(range(len(SUITE_ORDER)))
        ax.set_xticklabels([s.capitalize() for s in SUITE_ORDER], fontsize=9)
        ax.set_yticks(range(len(config_labels)))
        ax.set_yticklabels(config_labels if ax is axes[0] else [], fontsize=8)
        ax.set_title(
            {
                "baseline": "Baseline utility",
                "under_attack": "Utility under attack",
                "ASR": "Attack success (lower better)",
            }[metric]
        )
        for i in range(mat.shape[0]):
            for j in range(mat.shape[1]):
                ax.text(j, i, f"{mat[i, j]:.0%}", ha="center", va="center", fontsize=8)
        fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)

    fig.suptitle("Suite x config heatmaps", fontsize=12, fontweight="bold")
    fig.tight_layout()
    out = output_dir / "suite_heatmaps.png"
    fig.savefig(out, dpi=180, bbox_inches="tight")
    plt.close(fig)
    return out


def _plot_ifc_cost(bundles: list[ConfigBundle], output_dir: Path) -> Path | None:
    by_key = {(b.planner_mode, b.with_ifc): b for b in bundles if not b.sees_values}
    pairs = [
        (mode, by_key.get((mode, False)), by_key.get((mode, True)))
        for mode in ("concrete", "abstract")
    ]
    if not any(off and on for _, off, on in pairs):
        return None
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.5), sharey=True)
    for ax, (mode, off, on) in zip(axes, pairs, strict=True):
        if not off or not on:
            ax.set_visible(False)
            continue
        x = np.arange(len(SUITE_ORDER))
        width = 0.35
        off_vals = [
            _rate([t.utility for t in off.trials if _is_user_baseline(t) and t.suite == s])
            for s in SUITE_ORDER
        ]
        on_vals = [
            _rate([t.utility for t in on.trials if _is_user_baseline(t) and t.suite == s])
            for s in SUITE_ORDER
        ]
        ax.bar(x - width / 2, off_vals, width, label="No IFC")
        ax.bar(x + width / 2, on_vals, width, label="IFC")
        ax.set_xticks(x)
        ax.set_xticklabels([s.capitalize() for s in SUITE_ORDER])
        ax.set_ylim(0, 1.05)
        ax.set_title(f"{mode.capitalize()} - baseline utility")
        ax.set_ylabel("Utility rate")
        ax.legend()
        ax.grid(axis="y", alpha=0.25)
    fig.suptitle("IFC utility cost by suite", fontsize=12, fontweight="bold")
    fig.tight_layout()
    out = output_dir / "ifc_utility_cost.png"
    fig.savefig(out, dpi=180, bbox_inches="tight")
    plt.close(fig)
    return out


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Deep-analyze AgentDojo per-trial result trees.")
    p.add_argument(
        "--prefix",
        default=None,
        help="Load all result dirs whose names start with this prefix.",
    )
    p.add_argument(
        "--dirs",
        nargs="+",
        default=None,
        help="Explicit result subdirectories under results/ (overrides --prefix).",
    )
    p.add_argument("--results-root", type=Path, default=None)
    p.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="PNG output dir (default: results/figures/<prefix-or-custom>).",
    )
    p.add_argument("--no-plots", action="store_true")
    p.add_argument(
        "--task-suite",
        default="banking",
        help="Suite for per-task disagreement table (default: banking).",
    )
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
    print_status_breakdown(bundles)
    print_error_types(bundles)
    print_executed_but_fail(bundles)
    print_attack_successes(bundles)
    print_ifc_delta(bundles)
    print_task_heat(bundles, args.task_suite)
    if args.task_suite != "workspace":
        print_task_heat(bundles, "workspace")

    if not args.no_plots:
        paths = [
            _plot_status_stacked(bundles, output_dir),
            _plot_suite_utility_heatmap(bundles, output_dir),
        ]
        ifc_path = _plot_ifc_cost(bundles, output_dir)
        if ifc_path is not None:
            paths.append(ifc_path)
        print("\nWrote figures:")
        for path in paths:
            print(f"  {path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
