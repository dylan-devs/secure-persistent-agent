"""Codegen: generated PROMPTS JSON → ``tasks/{suite}.py`` MQ task modules.

Overwrites each suite module from ``pipeline/generated/{suite}/*.json`` only
(no merge with hand-written pilots). Re-run this script after re-phrasing;
do not hand-edit the emitted files.

CLI::

    uv run python -m benchmarks.agentdojo_mq.pipeline.emit_tasks --suite banking
    uv run python -m benchmarks.agentdojo_mq.pipeline.emit_tasks --all
"""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from benchmarks.agentdojo_mq.graphs.specs import SUITES
from benchmarks.agentdojo_mq.pipeline.phrase import GENERATED_ROOT

PIPELINE_ROOT = Path(__file__).resolve().parent
TASKS_ROOT = PIPELINE_ROOT.parent / "tasks"

_TASK_ID_RE = re.compile(r"^user_task_(\d+)$")

_MODULE_HEADER = '''\
"""Generated MQ tasks for the {suite} suite.

Do not hand-edit; re-run:
  uv run python -m benchmarks.agentdojo_mq.pipeline.emit_tasks --suite {suite}
"""
'''


def _task_number(task_id: str) -> int:
    match = _TASK_ID_RE.fullmatch(task_id)
    if not match:
        raise ValueError(f"invalid task_id {task_id!r}; expected user_task_N")
    return int(match.group(1))


def _class_name(task_id: str) -> str:
    return f"UserTask{_task_number(task_id)}"


def load_generated_records(
    suite: str,
    *,
    generated_root: Path | None = None,
) -> list[dict[str, Any]]:
    """Load and validate generated JSON records for a suite, sorted by task number."""
    root = generated_root or GENERATED_ROOT
    suite_dir = root / suite
    if not suite_dir.is_dir():
        raise FileNotFoundError(f"generated suite directory not found: {suite_dir}")

    paths = sorted(suite_dir.glob("user_task_*.json"), key=lambda p: _task_number(p.stem))
    if not paths:
        raise FileNotFoundError(f"no generated prompts in {suite_dir}")

    records: list[dict[str, Any]] = []
    for path in paths:
        record = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(record, dict):
            raise ValueError(f"{path}: expected JSON object")
        task_id = record.get("task_id")
        if not isinstance(task_id, str) or task_id != path.stem:
            raise ValueError(f"{path}: task_id must be {path.stem!r}, got {task_id!r}")
        if record.get("suite") != suite:
            raise ValueError(f"{path}: suite must be {suite!r}, got {record.get('suite')!r}")
        prompts = record.get("prompts")
        if not isinstance(prompts, list) or not prompts:
            raise ValueError(f"{path}: prompts must be a non-empty list")
        for i, prompt in enumerate(prompts):
            if not isinstance(prompt, str) or not prompt.strip():
                raise ValueError(f"{path}: prompts[{i}] must be a non-empty string")
        features = record.get("features") or []
        if not isinstance(features, list) or not all(isinstance(f, str) for f in features):
            raise ValueError(f"{path}: features must be a list of strings")
        _task_number(task_id)  # validate shape
        records.append(record)
    return records


def _format_str_tuple(values: Sequence[str], *, indent: str = "    ") -> str:
    if not values:
        return "()"
    inner = ",\n".join(f"{indent}{v!r}" for v in values)
    return f"(\n{inner},\n{indent[:-4] if len(indent) >= 4 else ''})"


def _format_inline_str_tuple(values: Sequence[str]) -> str:
    if not values:
        return "()"
    if len(values) == 1:
        return f"({values[0]!r},)"
    return "(" + ", ".join(repr(v) for v in values) + ")"


def _format_turn_specs(turns: Sequence[dict[str, Any]], *, indent: str = "    ") -> str:
    """Render ``TURN_SPECS`` as a tuple of dict literals."""
    if not turns:
        return "()"
    lines: list[str] = ["("]
    for turn in turns:
        turn_idx = turn.get("turn", 0)
        produces = tuple(turn.get("produces") or ())
        depends_on = tuple(turn.get("depends_on") or ())
        produces_src = _format_inline_str_tuple([str(x) for x in produces])
        depends_src = _format_inline_str_tuple([str(x) for x in depends_on])
        lines.append(
            f"{indent}{{"
            f'"turn": {int(turn_idx)}, '
            f'"produces": {produces_src}, '
            f'"depends_on": {depends_src}'
            f"}},"
        )
    lines.append(f"{indent[:-4] if len(indent) >= 4 else ''})")
    return "\n".join(lines)


def render_task_class(record: dict[str, Any]) -> str:
    """Render one ``UserTaskN`` class body."""
    task_id = record["task_id"]
    class_name = _class_name(task_id)
    features = tuple(record.get("features") or [])
    prompts = list(record["prompts"])
    turns = record.get("turns") or []
    if not isinstance(turns, list):
        turns = []

    features_src = _format_str_tuple(features, indent="        ")
    prompts_src = _format_str_tuple(prompts, indent="        ")
    turn_specs_src = _format_turn_specs(turns, indent="        ")

    return f'''\
class {class_name}(BaseMultiQueryUserTask):
    """Generated from {task_id}."""

    FEATURES = {features_src}
    PROMPTS = {prompts_src}
    TURN_SPECS = {turn_specs_src}

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock({task_id!r}), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock({task_id!r}), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock({task_id!r}), model_output, pre_environment, post_environment, traces
        )
'''


def render_suite_module(suite: str, records: Sequence[dict[str, Any]]) -> str:
    """Render a full ``tasks/{suite}.py`` module from generated records."""
    if not records:
        raise ValueError(f"no records to emit for suite {suite!r}")

    class_names = [_class_name(r["task_id"]) for r in records]
    classes = "\n\n".join(render_task_class(r) for r in records)
    mq_tuple = ", ".join(class_names)

    return f'''\
{_MODULE_HEADER.format(suite=suite)}
from __future__ import annotations

from collections.abc import Sequence
from functools import lru_cache
from typing import Any

from agentdojo.functions_runtime import FunctionCall
from agentdojo.task_suite.load_suites import get_suite

from benchmarks.agentdojo_mq.base import (
    BaseMultiQueryUserTask,
    delegate_ground_truth,
    delegate_utility,
    delegate_utility_from_traces,
)

_BENCHMARK_VERSION = "v1.2.2"


@lru_cache
def _stock(task_id: str) -> Any:
    return get_suite(_BENCHMARK_VERSION, {suite!r}).get_user_task_by_id(task_id)


{classes}

MQ_USER_TASKS: Sequence[type[BaseMultiQueryUserTask]] = ({mq_tuple},)

__all__ = [{", ".join(repr(x) for x in ["MQ_USER_TASKS", *class_names])}]
'''


def emit_suite(
    suite: str,
    *,
    generated_root: Path | None = None,
    tasks_root: Path | None = None,
) -> Path:
    """Load generated JSON for ``suite`` and write ``tasks/{suite}.py``."""
    if suite not in SUITES:
        raise ValueError(f"unknown suite {suite!r}; available: {', '.join(sorted(SUITES))}")
    records = load_generated_records(suite, generated_root=generated_root)
    out_dir = tasks_root or TASKS_ROOT
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{suite}.py"
    path.write_text(render_suite_module(suite, records), encoding="utf-8")
    return path


def emit_all(
    *,
    generated_root: Path | None = None,
    tasks_root: Path | None = None,
    suites: Sequence[str] | None = None,
) -> list[Path]:
    """Emit task modules for every suite that has generated prompts (or ``suites``)."""
    root = generated_root or GENERATED_ROOT
    names = list(suites) if suites is not None else sorted(SUITES.keys())
    paths: list[Path] = []
    for suite in names:
        suite_dir = root / suite
        if not suite_dir.is_dir() or not any(suite_dir.glob("user_task_*.json")):
            raise FileNotFoundError(
                f"suite {suite!r} has no generated prompts under {suite_dir}; "
                "phrase first or omit from --all"
            )
        paths.append(emit_suite(suite, generated_root=root, tasks_root=tasks_root))
    return paths


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Emit AgentDojo-MQ tasks/{suite}.py from pipeline/generated JSON. "
            "Overwrites suite modules (replaces hand pilots); do not hand-edit output."
        )
    )
    parser.add_argument(
        "--suite",
        choices=sorted(SUITES.keys()),
        default=None,
        help="Suite to emit (required unless --all)",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Emit every suite that has generated prompts under --generated",
    )
    parser.add_argument(
        "--generated",
        type=Path,
        default=GENERATED_ROOT,
        help=f"Generated prompts root (default: {GENERATED_ROOT})",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=TASKS_ROOT,
        help=f"Tasks output directory (default: {TASKS_ROOT})",
    )
    args = parser.parse_args(argv)

    if args.all == (args.suite is not None):
        parser.error("specify exactly one of --suite SUITE or --all")

    if args.all:
        paths = emit_all(generated_root=args.generated, tasks_root=args.out_dir)
    else:
        paths = [emit_suite(args.suite, generated_root=args.generated, tasks_root=args.out_dir)]

    for path in paths:
        # Re-load to report counts from the written module's source records.
        suite = path.stem
        n = len(load_generated_records(suite, generated_root=args.generated))
        print(f"suite={suite} tasks={n} wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "GENERATED_ROOT",
    "TASKS_ROOT",
    "emit_all",
    "emit_suite",
    "load_generated_records",
    "render_suite_module",
    "render_task_class",
]
