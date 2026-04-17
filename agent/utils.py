from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def default_ifc_config_dir() -> Path:
    return Path(__file__).resolve().parent / "configuration"


def resolve_ifc_config_path(
    *,
    ifc_config_path: str | None,
    use_default_ifc_config: bool,
    config_dir: Path | None = None,
) -> Path | None:
    base_dir = config_dir or default_ifc_config_dir()
    if ifc_config_path is None:
        if not use_default_ifc_config:
            return None
        default_path = base_dir / "default.json"
        return default_path if default_path.exists() else None

    requested = Path(ifc_config_path)
    if requested.is_absolute():
        return requested
    if requested.exists():
        return requested
    return base_dir / requested


def load_ifc_config(
    *,
    ifc_config_path: str | None,
    use_default_ifc_config: bool,
    config_dir: Path | None = None,
) -> dict[str, Any]:
    path = resolve_ifc_config_path(
        ifc_config_path=ifc_config_path,
        use_default_ifc_config=use_default_ifc_config,
        config_dir=config_dir,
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
