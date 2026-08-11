from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from benchmarks.agentdojo.adapter import _functions_to_tool_set


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="benchmark-agentdojo-tool-schemas",
        description="Print AgentDojo tool input/output schemas for a suite.",
    )
    parser.add_argument(
        "--suite",
        required=True,
        help="Suite name (e.g. workspace, slack, travel, banking).",
    )
    parser.add_argument(
        "--benchmark-version",
        default="v1.2.2",
        help="AgentDojo benchmark version.",
    )
    parser.add_argument(
        "--as-json",
        action="store_true",
        help="Print full schema payload as pretty JSON.",
    )
    parser.add_argument(
        "--show-docstrings",
        action="store_true",
        help="Include full tool docstrings in text output.",
    )
    parser.add_argument(
        "--max-tools",
        type=int,
        default=None,
        help="Optional cap on number of tools to print (e.g. 1).",
    )
    parser.add_argument(
        "--output",
        "-o",
        type=Path,
        default=None,
        help="Write output to this file instead of stdout.",
    )
    return parser


def _load_suite_tools(*, benchmark_version: str, suite_name: str) -> list[Any]:
    from agentdojo.task_suite.load_suites import get_suite

    suite = get_suite(benchmark_version, suite_name)
    return list(suite.tools)


def _render_human(
    *,
    benchmark_version: str,
    suite_name: str,
    tools: list[Any],
    tool_schemas: dict[str, Any],
    show_docstrings: bool,
) -> str:
    lines: list[str] = []
    lines.append(
        f"Suite '{suite_name}' ({benchmark_version}) -> {len(tools)} tool(s)"
    )
    lines.append("=" * 80)

    output_registry = tool_schemas.get("output_schemas", {})
    input_registry = tool_schemas.get("input_schemas", {})

    for fn in tools:
        name = str(getattr(fn, "name", "unknown"))
        desc = str(getattr(fn, "description", "")).strip()
        return_type = getattr(fn, "return_type", None)
        return_type_repr = repr(return_type) if return_type is not None else "None"
        doc = str(getattr(fn, "full_docstring", "")).strip()

        lines.append(f"Tool: {name}")
        lines.append(f"  Return type hint: {return_type_repr}")
        if desc:
            lines.append(f"  Description: {desc}")
        if show_docstrings and doc:
            lines.append("  Docstring:")
            for doc_line in doc.splitlines():
                lines.append(f"    {doc_line}")

        lines.append("  Input schema:")
        lines.append(json.dumps(input_registry.get(name, {}), indent=2, ensure_ascii=True))
        lines.append("  Output schema:")
        lines.append(json.dumps(output_registry.get(name, {}), indent=2, ensure_ascii=True))
        lines.append("-" * 80)

    return "\n".join(lines)


def _emit_output(text: str, output_path: Path | None) -> None:
    if output_path is None:
        print(text)
        return
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(text, encoding="utf-8")
    print(f"Wrote {output_path}", file=sys.stderr)


def main() -> int:
    args = _build_parser().parse_args()
    if args.max_tools is not None and args.max_tools < 1:
        raise ValueError("--max-tools must be >= 1")

    tools = _load_suite_tools(
        benchmark_version=args.benchmark_version,
        suite_name=args.suite,
    )
    if args.max_tools is not None:
        tools = tools[: args.max_tools]
    runtime_functions = {str(getattr(fn, "name", "")): fn for fn in tools}
    tool_set = _functions_to_tool_set(runtime_functions)
    payload = {
        "suite": args.suite,
        "benchmark_version": args.benchmark_version,
        "tool_count": len(tools),
        "tool_names": [str(getattr(fn, "name", "")) for fn in tools],
        "input_schemas": tool_set.to_input_schemas(),
        "output_schemas": tool_set.to_output_schemas(),
    }

    if args.as_json:
        text = json.dumps(payload, indent=2, ensure_ascii=True)
    else:
        text = _render_human(
            benchmark_version=args.benchmark_version,
            suite_name=args.suite,
            tools=tools,
            tool_schemas=payload,
            show_docstrings=args.show_docstrings,
        )

    _emit_output(text, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
