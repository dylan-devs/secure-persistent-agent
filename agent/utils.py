from __future__ import annotations

import json
from pathlib import Path
from typing import Any



def resolve_ifc_config_path(
    *,
    ifc_config_path: str | None,
) -> Path | None:
    if ifc_config_path is not None:
        requested = Path(ifc_config_path)
        if requested.is_absolute():
            return requested
        if requested.exists():
            return requested
    return None


def load_ifc_config(
    *,
    ifc_config_path: str | None,
) -> dict[str, Any]:
    path = resolve_ifc_config_path(
        ifc_config_path=ifc_config_path,
    )
    if path is None:
        return {}
    try:
        raw_text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"unable to read ifc config file: {path}") from exc
    try:
        payload = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"ifc config file is not valid JSON: {path}") from exc
    if not isinstance(payload, dict):
        raise ValueError("ifc config file must contain a JSON object")
    return payload
