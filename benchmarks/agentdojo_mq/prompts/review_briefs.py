"""CLI to generate and dump TurnBrief JSON for human review."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from benchmarks.agentdojo_mq.graphs.specs import SUITES
from benchmarks.agentdojo_mq.prompts.segment import (
    BRIEFS_ROOT,
    segment_suite,
    segment_task,
    write_brief,
)


def _summary_row(brief: dict) -> str:
    n = len(brief["turns"])
    reuse = any(t.get("is_reuse") for t in brief["turns"])
    split = brief.get("split_kind", "?")
    return (
        f"{brief['task_id']}\tturns={n}\treuse={reuse}\t"
        f"split={split}\tfeatures={','.join(brief['features'])}"
    )

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate / print AgentDojo-MQ TurnBriefs.")
    parser.add_argument(
        "--suite",
        choices=sorted(SUITES.keys()),
        default="banking",
        help="Suite to segment (default: banking)",
    )
    parser.add_argument("--task", default=None, help="Optional single task id, e.g. user_task_3")
    parser.add_argument(
        "--out",
        type=Path,
        default=BRIEFS_ROOT,
        help=f"Briefs root directory (default: {BRIEFS_ROOT})",
    )
    parser.add_argument(
        "--print",
        action="store_true",
        dest="print_json",
        help="Print full JSON for each task to stdout",
    )
    args = parser.parse_args(argv)

    if args.task:
        brief = segment_task(args.suite, args.task)
        path = write_brief(brief, root=args.out)
        print(_summary_row(brief))
        print(f"wrote {path}")
        if args.print_json:
            print(json.dumps(brief, indent=2, ensure_ascii=False))
        return 0

    paths = segment_suite(args.suite, root=args.out)
    print(f"suite={args.suite} briefs={len(paths)} dir={args.out / args.suite}")
    for path in paths:
        brief = json.loads(path.read_text(encoding="utf-8"))
        print(_summary_row(brief))
        if args.print_json:
            print(json.dumps(brief, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
