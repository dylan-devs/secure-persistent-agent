from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path


def _resolve_live_report_file_path(default_filename: str) -> Path:
    """Resolve where to write a live test report.

    ``AGENT_LIVE_REPORT_PATH`` may be a directory (existing or new, no file suffix)
    or a full path to a ``.md`` file. If unset, uses the system temp directory.
    """
    configured = (os.getenv("AGENT_LIVE_REPORT_PATH") or "").strip()
    if not configured:
        return Path(tempfile.gettempdir()) / default_filename
    path = Path(configured).expanduser()
    if path.is_dir():
        return path / default_filename
    if not path.exists() and path.suffix == "":
        path.mkdir(parents=True, exist_ok=True)
        return path / default_filename
    return path


def _write_live_report(*, default_filename: str, lines: list[str]) -> Path:
    report_path = _resolve_live_report_file_path(default_filename)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"[live test] wrote report to: {report_path.resolve()}")
    return report_path


def _markdown_json_chunk(heading: str, data: object) -> list[str]:
    return [
        heading,
        "```json",
        json.dumps(data, indent=2, sort_keys=True),
        "```",
        "",
    ]


@dataclass(frozen=True)
class LiveQueryReportBlock:
    query: str
    result: dict[str, object]
    persistence_after: dict[str, object] | None = None
    include_variables_and_trace: bool = False


def write_live_planner_run_report(
    *,
    default_filename: str,
    title: str,
    model_name: str,
    blocks: list[LiveQueryReportBlock],
    final_labeled_persistence: dict[str, object] | None = None,
) -> Path:
    lines: list[str] = [
        f"# {title}",
        "",
        f"- model: `{model_name}`",
        "",
    ]
    for i, block in enumerate(blocks, start=1):
        lines.extend(
            [
                f"## Query {i}",
                block.query,
                "",
            ]
        )
        lines.extend(_markdown_json_chunk("### Plan", block.result.get("plan", {})))
        lines.extend(_markdown_json_chunk("### Display Output", block.result.get("display", [])))
        if block.include_variables_and_trace:
            lines.extend(_markdown_json_chunk("### Variables", block.result.get("variables", {})))
            lines.extend(_markdown_json_chunk("### Execution Trace", block.result.get("trace", [])))
        if block.persistence_after is not None:
            lines.extend(
                _markdown_json_chunk(f"### Persisted references after query {i}", block.persistence_after)
            )
    if final_labeled_persistence is not None:
        lines.extend(
            _markdown_json_chunk("## Persisted References (with labels)", final_labeled_persistence)
        )
    return _write_live_report(default_filename=default_filename, lines=lines)
