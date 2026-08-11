"""Emit Graphviz .gv files from suite graph specs."""

from __future__ import annotations

import argparse
import shutil
import subprocess
from pathlib import Path
from typing import Any

from benchmarks.agentdojo_mq.graphs.clusters import (
    flat_cluster_ids,
    inner_clusters,
    is_nested,
    node_id_set,
    parent_scope_ids,
)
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


def _make_emit_node(
    lines: list[str],
    nodes_by_id: dict[str, dict[str, Any]],
) -> Any:
    def emit_node(n: dict[str, Any], indent: str = "  ") -> None:
        style = KIND_STYLE[n["kind"]]
        attrs = ", ".join(f"{k}={v}" for k, v in style.items())
        lines.append(f'{indent}{n["id"]} [label="{_esc(n["label"])}", {attrs}];')

    return emit_node


def _emit_flat_cluster(
    lines: list[str],
    nodes_by_id: dict[str, dict[str, Any]],
    index: str,
    name: str,
    node_ids: list[str],
    *,
    indent: str = "  ",
) -> None:
    emit_node = _make_emit_node(lines, nodes_by_id)
    lines.append(f"{indent}subgraph {index} {{")
    lines.append(f'{indent}  label="{_esc(name)}";')
    lines.append(f"{indent}  style=dashed;")
    lines.append(f'{indent}  color="#9AA0A6";')
    for nid in node_ids:
        emit_node(nodes_by_id[nid], indent=f"{indent}  ")
    lines.append(f"{indent}}}")
    lines.append("")


def _emit_nested_cluster(
    lines: list[str],
    nodes_by_id: dict[str, dict[str, Any]],
    index: str,
    name: str,
    payload: dict[str, Any],
    *,
    all_ids: list[str],
    claimed_before: set[str],
    indent: str = "  ",
) -> set[str]:
    scope = parent_scope_ids(payload, all_ids=all_ids, claimed=claimed_before)
    allowed = set(scope)
    inner = inner_clusters(payload)
    inner_claimed: set[str] = set()
    for _sub_name, sub_payload in inner:
        if isinstance(sub_payload, list):
            inner_claimed.update(flat_cluster_ids(sub_payload, allowed=allowed))

    prefix = [nid for nid in scope if nid not in inner_claimed]
    emit_node = _make_emit_node(lines, nodes_by_id)

    lines.append(f"{indent}subgraph {index} {{")
    lines.append(f'{indent}  label="{_esc(name)}";')
    lines.append(f"{indent}  style=dashed;")
    lines.append(f'{indent}  color="#9AA0A6";')
    for nid in prefix:
        emit_node(nodes_by_id[nid], indent=f"{indent}  ")
    for j, (sub_name, sub_payload) in enumerate(inner):
        if isinstance(sub_payload, list):
            sub_ids = flat_cluster_ids(sub_payload, allowed=allowed)
            _emit_flat_cluster(
                lines,
                nodes_by_id,
                f"{index}_{j}",
                sub_name,
                sub_ids,
                indent=f"{indent}  ",
            )
    lines.append(f"{indent}}}")
    lines.append("")
    return set(scope)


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

    clusters: list[tuple[str, Any]] = list(spec.get("clusters") or [])
    all_ids = [n["id"] for n in spec["nodes"]]
    allowed = node_id_set(spec)
    clustered_ids: set[str] = set()
    claimed: set[str] = set()

    nodes_by_id = {n["id"]: n for n in spec["nodes"]}

    for i, (cname, payload) in enumerate(clusters):
        if isinstance(payload, list):
            node_id_list = flat_cluster_ids(payload, allowed=allowed)
            clustered_ids.update(node_id_list)
            claimed.update(node_id_list)
            _emit_flat_cluster(lines, nodes_by_id, f"cluster_{i}", str(cname), node_id_list)
        elif is_nested(payload):
            scope_ids = _emit_nested_cluster(
                lines,
                nodes_by_id,
                f"cluster_{i}",
                str(cname),
                payload,
                all_ids=all_ids,
                claimed_before=claimed,
            )
            clustered_ids.update(scope_ids)
            claimed.update(scope_ids)

    emit_node = _make_emit_node(lines, nodes_by_id)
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
