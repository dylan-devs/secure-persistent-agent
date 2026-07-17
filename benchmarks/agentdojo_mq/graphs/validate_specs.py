"""Validate graph specs against taxonomy markdown."""

from __future__ import annotations

import re
from pathlib import Path

from benchmarks.agentdojo_mq.graphs.specs import SUITES

TAXONOMY_FEATURES = {"SEQ", "SEL", "COND", "FAN", "ORTH"}


def taxonomy_feature_set(features: list[str]) -> set[str]:
    return {f for f in features if f in TAXONOMY_FEATURES}


def main() -> None:
    md = Path("benchmarks/agentdojo_mq/benchmark_info/AgentDojoMT Taxonomy.md").read_text(
        encoding="utf-8"
    )
    pat = re.compile(
        r"^\| (user_task_\d+) \| \d+ \| ([^|]+) \| ([^|]+) \|",
        re.M,
    )
    suite_map: dict[str, dict] = {}
    for sec in re.split(r"^## ", md, flags=re.M):
        first = sec.split("\n", 1)[0].strip().lower()
        suite = None
        if first.startswith("workspace"):
            suite = "workspace"
        elif first.startswith("slack"):
            suite = "slack"
        elif first.startswith("travel"):
            suite = "travel"
        elif first.startswith("banking"):
            suite = "banking"
        if not suite:
            continue
        for m in pat.finditer(sec):
            tid, feats, consume = [x.strip() for x in m.groups()]
            feats_set = {f.strip() for f in feats.split(",")}
            suite_map.setdefault(suite, {})[tid] = (feats_set, consume)

    mismatches: list[str] = []
    for suite, graphs in SUITES.items():
        tax = suite_map.get(suite, {})
        for tid, spec in graphs.items():
            if tid not in tax:
                mismatches.append(f"{suite}/{tid} missing from taxonomy parse")
                continue
            feats, consume = tax[tid]
            spec_feats = taxonomy_feature_set(spec["features"])
            if spec_feats != feats:
                mismatches.append(
                    f"{suite}/{tid} features {spec_feats} vs {feats}"
                )
            if spec["consume"] != consume:
                mismatches.append(
                    f"{suite}/{tid} consume {spec['consume']} vs {consume}"
                )

    print("parsed", {k: len(v) for k, v in suite_map.items()})
    print("mismatches", len(mismatches))
    for m in mismatches:
        print(m)


if __name__ == "__main__":
    main()
