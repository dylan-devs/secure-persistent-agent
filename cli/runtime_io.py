from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any


def to_serializable(value: Any) -> Any:
    if is_dataclass(value):
        return {k: to_serializable(v) for k, v in asdict(value).items()}
    if isinstance(value, dict):
        return {str(k): to_serializable(v) for k, v in value.items()}
    if isinstance(value, list):
        return [to_serializable(item) for item in value]
    return value


def write_dump_file(
    *,
    dump_file: str,
    query: str,
    agent_result: Any,
    pretty: bool,
) -> None:
    payload = {
        "query": query,
        "agent_result": to_serializable(agent_result),
    }
    dump_path = Path(dump_file)
    dump_path.parent.mkdir(parents=True, exist_ok=True)
    if pretty:
        dump_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    else:
        dump_path.write_text(json.dumps(payload), encoding="utf-8")


def print_display(display: Any, pretty: bool) -> None:
    if pretty:
        print(json.dumps(display, indent=2))
    else:
        print(json.dumps(display))
