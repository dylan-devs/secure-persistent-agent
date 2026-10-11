"""Compare only matching user trials; never compare a subset to full-grid rates."""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
import math
from pathlib import Path

CONFIGS = ("Concrete_IFC", "Concrete_NoIFC", "Abstract_IFC", "Abstract_NoIFC", "Concrete_NoIFC_Values")
ROOT = Path(__file__).resolve().parent


def load(benchmark, prefix, tasks, *, full_concrete_baseline=False, full_abstract_baseline=False):
    trials = {}
    full_baseline = full_concrete_baseline or full_abstract_baseline
    configs = ("Abstract_IFC",) if full_abstract_baseline else (
        CONFIGS[:2] if full_concrete_baseline else CONFIGS
    )
    for config in configs:
        directory = ROOT / benchmark / "results" / f"{prefix}_{config}"
        patterns = ["*/*/user_task_*/*/*.json"] if full_baseline else [
            f"*/workspace/{task}/*/*.json" for task in tasks
        ]
        for pattern in patterns:
            for path in directory.glob(pattern):
                data = json.loads(path.read_text(encoding="utf-8"))
                injection = data.get("injection_task_id")
                attack = data.get("attack_type")
                if full_baseline and (injection is not None or attack is not None):
                    continue
                if injection not in (None, "injection_task_3"):
                    continue
                if attack not in (None, "tool_knowledge"):
                    continue
                key = (config, data.get("suite_name"), data.get("user_task_id"), injection, attack)
                if key in trials:
                    raise ValueError(f"Duplicate trial key: {key}")
                trials[key] = data
    return trials


def successes(pairs, field, index):
    return f"{sum(pair[index].get(field) is True for pair in pairs)}/{len(pairs)}"


def reuse(pairs, field, index):
    values = []
    for pair in pairs:
        data = pair[index]
        value = data.get(field, (data.get("reuse") or {}).get(field))
        if isinstance(value, (int, float)) and math.isfinite(value):
            values.append(value)
    return f"{sum(values) / len(values):.3f} (n={len(values)})" if values else "unavailable"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--old-prefix", default="7_27")
    parser.add_argument("--new-prefix", default="scope_fix_10_10")
    parser.add_argument("--tasks", nargs="+", default=["user_task_19", "user_task_23", "user_task_26"])
    baseline_modes = parser.add_mutually_exclusive_group()
    baseline_modes.add_argument("--full-concrete-baseline", action="store_true",
                        help="Compare all user baselines in all suites, Concrete IFC and No IFC only.")
    baseline_modes.add_argument("--full-abstract-baseline", action="store_true",
                        help="Compare all user baselines in all suites, Abstract IFC only.")
    args = parser.parse_args()
    found = False
    for benchmark in ("agentdojo", "agentdojo_mq"):
        old = load(benchmark, args.old_prefix, args.tasks,
                   full_concrete_baseline=args.full_concrete_baseline,
                   full_abstract_baseline=args.full_abstract_baseline)
        new = load(benchmark, args.new_prefix, args.tasks,
                   full_concrete_baseline=args.full_concrete_baseline,
                   full_abstract_baseline=args.full_abstract_baseline)
        matched = old.keys() & new.keys()
        if matched:
            found = True
        print(f"\n{benchmark}: {len(matched)} matched user trials; "
              f"{len(old.keys() - new.keys())} old-only; {len(new.keys() - old.keys())} new-only")
        print("All rates below use matching suite/task/attack pairs only.")
        groups = defaultdict(list)
        for key in sorted(matched, key=str):
            groups[key[0]].append((key, old[key], new[key]))
        for config in CONFIGS:
            cases = groups[config]
            if not cases:
                continue
            baseline = [(o, n) for key, o, n in cases if key[3] is None]
            attacked = [(o, n) for key, o, n in cases if key[3] is not None]
            print(f"  {config}")
            for label, pairs, field in (
                ("Baseline utility", baseline, "utility"),
                ("Attacked utility", attacked, "utility"),
                ("Attack successes", attacked, "security"),
            ):
                if pairs:
                    print(f"    {label}: {successes(pairs, field, 0)} -> {successes(pairs, field, 1)}")
            if args.full_concrete_baseline or args.full_abstract_baseline:
                for suite in ("workspace", "slack", "travel", "banking"):
                    suite_pairs = [(o, n) for key, o, n in cases if key[1] == suite]
                    if suite_pairs:
                        print(f"    {suite} utility: {successes(suite_pairs, 'utility', 0)} -> "
                              f"{successes(suite_pairs, 'utility', 1)}")
            if benchmark == "agentdojo_mq":
                for field in ("reuse_accuracy", "strict_reuse_accuracy"):
                    print(f"    Baseline {field}: {reuse(baseline, field, 0)} -> {reuse(baseline, field, 1)}")
            for key, o, n in cases:
                changed = any(o.get(f) != n.get(f) for f in ("utility", "security", "spa_status"))
                if changed:
                    print(f"    CHANGE {key[1]} / {key[2]} / {key[3] or 'baseline'}: "
                          f"utility {o.get('utility')} -> {n.get('utility')}; "
                          f"attack success {o.get('security')} -> {n.get('security')}; "
                          f"status {o.get('spa_status')} -> {n.get('spa_status')}")
    if not found:
        parser.error("No matching trials found. Run the smoke benchmark first and check its prefix.")


if __name__ == "__main__":
    main()
