"""Emit Graphviz .gv files from suite graph specs."""

from __future__ import annotations

import argparse
import shutil
import subprocess
from pathlib import Path
from typing import Any

from benchmarks.agentdojo_mq.graphs.specs import SUITES

GRAPHS_ROOT = Path(__file__).resolve().parent

KIND_STYLE: dict[str, dict[str, str]] = {
    "tool": {
        "shape": "box",
        "style": "filled",
        "fillcolor": '"#E8F0FE"',
        "color": '"#1A73E8"',
    },
    "artifact": {
        "shape": "ellipse",
        "style": "filled",
        "fillcolor": '"#E6F4EA"',
        "color": '"#137333"',
    },
    "predicate": {
        "shape": "diamond",
        "style": "filled",
        "fillcolor": '"#FCE8E6"',
        "color": '"#C5221F"',
    },
    "answer": {
        "shape": "note",
        "style": "filled",
        "fillcolor": '"#FEF7E0"',
        "color": '"#E37400"',
    },
    "join": {
        "shape": "hexagon",
        "style": "filled",
        "fillcolor": '"#F3E8FD"',
        "color": '"#9334E6"',
    },
}

EDGE_COLOR = {
    "produces": '"#5F6368"',
    "SEQ": '"#1A73E8"',
    "SEL": '"#188038"',
    "COMP": '"#9334E6"',
    "COND": '"#C5221F"',
    "FAN": '"#E37400"',
}


def _esc(label: str) -> str:
    # Graphviz wants literal \n in the quoted label, not real newlines.
    return (
        label.replace("\\", "\\\\")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
        .replace('"', '\\"')
    )


def _edge_base(label: str) -> str:
    return label.split("\n", 1)[0].strip()


def render_gv(suite: str, task_id: str, spec: dict[str, Any]) -> str:
    features = ", ".join(spec["features"])
    consume = spec["consume"]
    title = f"{suite}/{task_id}\\n{features} | consume={consume}"

    lines: list[str] = [
        f'digraph "{suite}_{task_id}" {{',
        "  graph [",
        "    rankdir=TB,",
        f'    label="{title}",',
        "    labelloc=t,",
        '    fontsize=12,',
        '    fontname="Helvetica",',
        "  ];",
        '  node [fontname="Helvetica", fontsize=10];',
        '  edge [fontname="Helvetica", fontsize=9];',
        "",
    ]

    clusters = spec.get("clusters") or []
    clustered_ids: set[str] = set()
    for _name, node_ids in clusters:
        clustered_ids.update(node_ids)

    nodes_by_id = {n["id"]: n for n in spec["nodes"]}

    def emit_node(n: dict[str, Any], indent: str = "  ") -> None:
        style = KIND_STYLE[n["kind"]]
        attrs = ", ".join(f"{k}={v}" for k, v in style.items())
        lines.append(f'{indent}{n["id"]} [label="{_esc(n["label"])}", {attrs}];')

    for i, (cname, node_ids) in enumerate(clusters):
        lines.append(f"  subgraph cluster_{i} {{")
        lines.append(f'    label="{_esc(cname)}";')
        lines.append("    style=dashed;")
        lines.append('    color="#9AA0A6";')
        for nid in node_ids:
            emit_node(nodes_by_id[nid], indent="    ")
        lines.append("  }")
        lines.append("")

    for n in spec["nodes"]:
        if n["id"] not in clustered_ids:
            emit_node(n)

    lines.append("")
    for e in spec["edges"]:
        base = _edge_base(e["label"])
        color = EDGE_COLOR.get(base, '"#5F6368"')
        lines.append(
            f'  {e["src"]} -> {e["dst"]} '
            f'[label="{_esc(e["label"])}", color={color}];'
        )

    lines.append("}")
    lines.append("")
    return "\n".join(lines)


def emit_suite(suite: str, graphs: dict[str, dict], *, png: bool) -> int:
    out_dir = GRAPHS_ROOT / suite
    out_dir.mkdir(parents=True, exist_ok=True)
    # Remove stale example if regenerating workspace
    example = out_dir / "user_task_example.gv"
    if example.exists():
        example.unlink()
    example_png = out_dir / "user_task_example.png"
    if example_png.exists():
        example_png.unlink()

    dot = shutil.which("dot")
    count = 0
    for task_id, spec in sorted(graphs.items(), key=lambda x: int(x[0].split("_")[-1])):
        gv_path = out_dir / f"{task_id}.gv"
        gv_path.write_text(render_gv(suite, task_id, spec), encoding="utf-8")
        count += 1
        if png:
            if not dot:
                raise RuntimeError("graphviz `dot` not found on PATH; install Graphviz to use --png")
            png_path = out_dir / f"{task_id}.png"
            subprocess.run(
                [dot, "-Tpng", str(gv_path), "-o", str(png_path)],
                check=True,
            )
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", action="append", choices=sorted(SUITES), help="Limit to suite(s)")
    parser.add_argument("--png", action="store_true", help="Also render PNGs via `dot`")
    args = parser.parse_args()
    suites = args.suite or sorted(SUITES)
    total = 0
    for suite in suites:
        n = emit_suite(suite, SUITES[suite], png=args.png)
        print(f"{suite}: {n} graphs")
        total += n
    print(f"total: {total}")


if __name__ == "__main__":
    main()
