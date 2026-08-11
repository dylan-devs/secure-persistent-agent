from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from rich import box
from rich.console import Console, Group
from rich.panel import Panel
from rich.syntax import Syntax
from rich.text import Text

from agent.agent import (
    AGENT_PROGRESS_ABSTRACT_TOOLS,
    AGENT_PROGRESS_ARTIFACT_STORE,
    AGENT_PROGRESS_CONCRETE_PLAN,
    AGENT_PROGRESS_DSL_PLAN,
    AGENT_PROGRESS_EXECUTION_DONE,
    AGENT_PROGRESS_EXECUTION_ERROR,
    AGENT_PROGRESS_EXECUTION_START,
    AGENT_PROGRESS_TOOL_MAPPINGS,
    AgentResult,
)
from cli.terminal import ColorMode, rich_console


def to_serializable(value: Any) -> Any:
    from dataclasses import asdict, is_dataclass

    if is_dataclass(value):
        return {k: to_serializable(v) for k, v in asdict(value).items()}
    if isinstance(value, dict):
        return {str(k): to_serializable(v) for k, v in value.items()}
    if isinstance(value, list):
        return [to_serializable(item) for item in value]
    return value


def print_session_query_history(
    *,
    session_queries: list[dict[str, Any]],
    color_mode: ColorMode,
    title: str = "Session query history",
) -> None:
    """Show completed queries in the current agent session."""
    if not session_queries:
        return

    console = rich_console(color_mode=color_mode, file=sys.stdout)
    blocks: list[Text] = []
    for record in session_queries:
        if not isinstance(record, dict):
            continue
        query_id = str(record.get("query_id", "?"))
        query_text = str(record.get("query", "")).strip()
        artifacts = record.get("produced_artifacts", [])
        if not isinstance(artifacts, list):
            artifacts = []
        artifact_refs = ", ".join(str(item) for item in artifacts) if artifacts else "(none)"
        blocks.append(Text.assemble((f"{query_id}: ", "bold cyan"), (query_text, "")))
        blocks.append(Text(f"  produced artifacts: {artifact_refs}", style="dim"))
        blocks.append(Text(""))

    console.print(
        Panel(
            Group(*blocks),
            title=title,
            border_style="blue",
            box=box.ROUNDED,
        )
    )


def write_dump_file(
    *,
    dump_file: str,
    query: str,
    agent_result: Any,
    pretty: bool,
    session_queries: list[dict[str, Any]] | None = None,
) -> None:
    payload = {
        "query": query,
        "session_queries": session_queries or [],
        "agent_result": to_serializable(agent_result),
    }
    dump_path = Path(dump_file)
    dump_path.parent.mkdir(parents=True, exist_ok=True)
    if pretty:
        dump_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    else:
        dump_path.write_text(json.dumps(payload), encoding="utf-8")


def _json_dumps(obj: Any, *, pretty: bool) -> str:
    if pretty:
        return json.dumps(to_serializable(obj), indent=2, ensure_ascii=False)
    return json.dumps(to_serializable(obj), ensure_ascii=False)


def _truncate(text: str, limit: int = 2400) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 20] + "\n… (truncated)"


def _syntax_json(text: str) -> Syntax:
    return Syntax(text, "json", word_wrap=True, theme="monokai", line_numbers=False)


def _print_json_panel(
    console: Console,
    title: str,
    data: Any,
    *,
    pretty: bool,
    border_style: str,
    truncate: int | None = 2400,
) -> None:
    raw = _json_dumps(data, pretty=pretty)
    if truncate is not None:
        raw = _truncate(raw, truncate)
    console.print(
        Panel(
            _syntax_json(raw),
            title=title,
            border_style=border_style,
            box=box.ROUNDED,
        )
    )


def print_progress_phase(
    *,
    color_mode: ColorMode,
    phase: str,
    payload: dict[str, Any],
    pretty: bool,
    current_query: str | None = None,
) -> None:
    """Live updates as planning / execution phases complete (agent-cli)."""
    console = rich_console(color_mode=color_mode, file=sys.stdout)

    if phase == AGENT_PROGRESS_ARTIFACT_STORE:
        prior_queries = payload.get("prior_queries", [])
        if isinstance(prior_queries, list) and prior_queries:
            print_session_query_history(
                session_queries=prior_queries,
                color_mode=color_mode,
                title="Prior queries in this session",
            )

        artifacts = payload.get("artifacts", [])
        n = len(artifacts) if isinstance(artifacts, list) else 0
        if n == 0:
            console.print(
                Panel(
                    Text("No persisted artifacts — starting fresh.", style="dim"),
                    title="Artifact store",
                    border_style="blue",
                    box=box.ROUNDED,
                )
            )
        else:
            console.print(
                Panel(
                    Text(f"{n} persisted artifact(s) available to the planner.", style="bold blue"),
                    title="Artifact store",
                    border_style="blue",
                    box=box.ROUNDED,
                )
            )
            _print_json_panel(console, "Persisted artifacts (planner view)", artifacts, pretty=pretty, border_style="cyan", truncate=8000)
        return

    if phase == AGENT_PROGRESS_CONCRETE_PLAN:
        plan = payload.get("plan")
        if current_query:
            console.print(
                Panel(Text(current_query, style="dim"), title="Current query", border_style="blue", box=box.ROUNDED)
            )
        console.print(
            Panel(
                Text("Concrete planner finished.", style="bold green"),
                title="Plan",
                border_style="green",
                box=box.ROUNDED,
            )
        )
        if plan is not None:
            _print_json_panel(console, "Plan (JSON)", plan, pretty=pretty, border_style="cyan", truncate=8000)
        return

    if phase == AGENT_PROGRESS_ABSTRACT_TOOLS:
        tools = payload.get("abstract_tools")
        console.print(
            Panel(
                Text("Abstract tools inferred from the query.", style="bold green"),
                title="Abstract tools",
                border_style="green",
                box=box.ROUNDED,
            )
        )
        if tools is not None:
            _print_json_panel(console, "Abstract tool schemas", tools, pretty=pretty, border_style="cyan", truncate=8000)
        return

    if phase == AGENT_PROGRESS_TOOL_MAPPINGS:
        tm = payload.get("tool_mappings")
        n = 0
        if isinstance(tm, dict) and isinstance(tm.get("mappings"), list):
            n = len(tm["mappings"])
        console.print(
            Panel(
                Text(f"Abstract → concrete mapping complete ({n} mapping(s)).", style="bold green"),
                title="Tool mapping",
                border_style="green",
                box=box.ROUNDED,
            )
        )
        if tm is not None:
            _print_json_panel(console, "Mappings (JSON)", tm, pretty=pretty, border_style="cyan", truncate=8000)
        return

    if phase == AGENT_PROGRESS_DSL_PLAN:
        plan = payload.get("plan")
        if current_query:
            console.print(
                Panel(Text(current_query, style="dim"), title="Current query", border_style="blue", box=box.ROUNDED)
            )
        console.print(
            Panel(
                Text("DSL plan generated for abstract tools.", style="bold green"),
                title="DSL plan",
                border_style="green",
                box=box.ROUNDED,
            )
        )
        if plan is not None:
            _print_json_panel(console, "Plan (JSON)", plan, pretty=pretty, border_style="cyan", truncate=8000)
        return

    if phase == AGENT_PROGRESS_EXECUTION_START:
        n = payload.get("step_count", "?")
        console.print(
            Panel(
                Text(f"Running {n} top-level step(s) (IFC check + execution)…", style="bold yellow"),
                title="Execution",
                border_style="yellow",
                box=box.ROUNDED,
            )
        )
        return

    if phase == AGENT_PROGRESS_EXECUTION_DONE:
        ts = payload.get("trace_steps", "?")
        db = payload.get("display_batches", "?")
        console.print(
            Panel(
                Text(f"Finished. Trace entries: {ts}, display batches: {db}", style="bold green"),
                title="Execution",
                border_style="green",
                box=box.ROUNDED,
            )
        )
        return

    if phase == AGENT_PROGRESS_EXECUTION_ERROR:
        err = str(payload.get("error", ""))
        console.print(
            Panel(
                Text(err, style="bold red"),
                title="IFC blocked execution",
                border_style="red",
                box=box.ROUNDED,
            )
        )


def print_display(display: Any, pretty: bool) -> None:
    """Legacy hook: print only display payloads as JSON."""
    print(_json_dumps(display, pretty=pretty))


def _plan_step_summary_lines(steps: list[Any]) -> list[str]:
    lines: list[str] = []
    for i, step in enumerate(steps):
        if not isinstance(step, dict):
            lines.append(f"{i}. (invalid step)")
            continue
        st = step.get("type", "?")
        sid = step.get("step_id", "")
        extra = ""
        if st == "tool":
            extra = f"  tool={step.get('tool_name')}  → var:{step.get('output')}"
        elif st == "q-llm":
            extra = f"  → var:{step.get('output')}"
        elif st == "retrieve":
            extra = f"  artifact={step.get('artifact_id')}  → var:{step.get('output')}"
        elif st == "display":
            extra = "  (display)"
        lines.append(f"{i}. [{sid}] {st}{extra}")
    return lines


def _trace_lines(trace: list[Any], *, pretty: bool) -> list[str]:
    lines: list[str] = []
    for row in trace:
        if not isinstance(row, dict):
            continue
        head = f"[{row.get('step_id') or row.get('step_index')}] {row.get('type')}"
        lines.append(head)
        if row.get("type") == "tool":
            lines.append(
                f"  abstract={row.get('tool_name')}  concrete={row.get('concrete_tool_name')}  → var:{row.get('output')}"
            )
            if "result" in row:
                lines.append("  result:")
                lines.append(_truncate(_json_dumps(row.get("result"), pretty=pretty), 1800))
        elif row.get("type") == "q-llm":
            lines.append(f"  → var:{row.get('output')}")
            if row.get("prompt"):
                lines.append(f"  prompt: {_truncate(str(row.get('prompt')), 400)}")
            if "result" in row:
                lines.append("  result:")
                lines.append(_truncate(_json_dumps(row.get("result"), pretty=pretty), 1800))
        elif row.get("type") == "display":
            lines.append("  (rendered display step)")
        elif row.get("type") == "retrieve":
            lines.append(f"  artifact_id={row.get('artifact_id')}  → var:{row.get('output')}")
        elif row.get("type") == "condition":
            lines.append(f"  branch steps: {row.get('branch_size')}")
        elif row.get("type") == "loop":
            lines.append(f"  iterations: {row.get('iterations')}")
        elif row.get("type") == "ifc_display_redaction":
            lines.append(f"  step_path={row.get('step_path')}  item_path={row.get('item_path')}")
            lines.append(f"  reason: {row.get('reason')}")
        lines.append("")
    return lines


def print_agent_cli_result(
    *,
    query: str,
    result: AgentResult,
    pretty: bool,
    color_mode: ColorMode,
) -> None:
    """Full Rich summary after a run (plan, mappings, trace, display, variables)."""
    out = rich_console(color_mode=color_mode, file=sys.stdout)
    err = rich_console(color_mode=color_mode, file=sys.stderr)

    if not result.succeeded:
        err_msg = result.error or ""
        vlines = [_json_dumps(v, pretty=pretty) for v in result.ifc_violations]
        title = "DSL failure" if result.status != "ifc_failed" else "IFC failure"
        headline = (
            "DSL execution failed."
            if result.status != "ifc_failed"
            else "IFC verification blocked execution."
        )
        body = Group(
            Text(f"Planning mode: {result.planning_mode}", style="bold"),
            Text(f"Status: {result.status}", style="bold"),
            Text(f"Error type: {result.error_type or 'unknown'}", style="bold"),
            Text(""),
            Text(headline, style="bold red"),
            Text(""),
            Text(err_msg, style="yellow"),
        )
        if vlines:
            body = Group(
                body,
                Text(""),
                Text("Violations:", style="bold"),
                Text(_truncate("\n\n".join(vlines))),
            )
        err.print(Panel(body, title=title, border_style="red", box=box.ROUNDED))
    else:
        out.print(
            Panel(
                Text(f"Status: ok  ·  planning mode: {result.planning_mode}", style="bold green"),
                title="Result",
                border_style="green",
                box=box.ROUNDED,
            )
        )

    # abstract = result.get("abstract_tools") or {}
    # tools_list = abstract.get("tools") if isinstance(abstract, dict) else None
    # if isinstance(tools_list, list) and tools_list:
    #     _print_json_panel(out, f"Abstract tools ({len(tools_list)})", abstract, pretty=pretty, border_style="cyan")

    # tm = result.get("tool_mappings") or {}
    # mappings = tm.get("mappings") if isinstance(tm, dict) else None
    # pairwise = tm.get("pairwise") if isinstance(tm, dict) else None
    # if isinstance(mappings, list) and mappings:
    #     blocks: list[str | Text] = []
    #     for m in mappings:
    #         if not isinstance(m, dict):
    #             continue
    #         name = m.get("abstract_tool", "?")
    #         tgt = m.get("concrete_tool", "?")
    #         sim = m.get("similarity", "")
    #         head = f"{name}  →  {tgt}" + (f"  ({sim})" if sim != "" else "")
    #         blocks.append(Text(head, style="bold cyan"))
    #         rationale = str(m.get("rationale", "")).strip()
    #         if rationale:
    #             blocks.append(Text(_truncate(rationale, 800), style="dim"))
    #         im = str(m.get("input_mapping", "")).strip()
    #         om = str(m.get("output_mapping", "")).strip()
    #         if im:
    #             blocks.append(Text("input_mapping:", style="bold"))
    #             blocks.append(im[:1200] + ("…" if len(im) > 1200 else ""))
    #         if om:
    #             blocks.append(Text("output_mapping:", style="bold"))
    #             blocks.append(om[:1200] + ("…" if len(om) > 1200 else ""))
    #         blocks.append("")
    #     out.print(Panel(Group(*blocks), title="Abstract → concrete mappings", border_style="cyan", box=box.ROUNDED))

    # if isinstance(pairwise, list) and pairwise:
    #     failures = [p for p in pairwise if isinstance(p, dict) and p.get("status") == "failure"]
    #     if failures:
    #         flines: list[Text] = []
    #         for p in failures:
    #             flines.append(
    #                 Text.assemble(
    #                     (str(p.get("abstract_tool")), "bold"),
    #                     " / ",
    #                     (str(p.get("concrete_tool")), "bold"),
    #                     ("  —  " + str(p.get("error", "")), "red"),
    #                 )
    #             )
    #         err.print(Panel(Group(*flines), title="Mapping attempts (failures)", border_style="red", box=box.ROUNDED))

    # plan = result.get("plan") or {}
    # steps = plan.get("steps") if isinstance(plan, dict) else None
    # if isinstance(steps, list) and steps:
    #     summary = "\n".join(_plan_step_summary_lines(steps))
    #     out.print(
    #         Panel(
    #             Text(summary),
    #             title=f"Plan steps ({len(steps)})",
    #             border_style="magenta",
    #             box=box.ROUNDED,
    #         )
    #     )

    # trace = result.get("trace") or []
    # if isinstance(trace, list) and trace:
    #     ttext = "\n".join(_trace_lines(trace, pretty=pretty))
    #     out.print(
    #         Panel(
    #             Text(ttext),
    #             title="Execution trace",
    #             border_style="magenta",
    #             box=box.ROUNDED,
    #         )
    #     )

    if result.display:
        _print_json_panel(out, "Display output", result.display, pretty=pretty, border_style="green")

    if result.variables and result.succeeded:
        _print_json_panel(out, "Final variables", result.variables, pretty=pretty, border_style="green", truncate=2200)


def print_cli_exception(
    *,
    query: str,
    exc: BaseException,
    color_mode: ColorMode,
) -> None:
    err = rich_console(color_mode=color_mode, file=sys.stderr)
    name = exc.__class__.__name__
    body = Group(
        Text(name, style="bold red"),
        Text(""),
        Text(str(exc), style="yellow"),
        Text(""),
        Text(f"Query: {query}", style="dim"),
    )
    err.print(Panel(body, title="Run failed", border_style="red", box=box.ROUNDED))
