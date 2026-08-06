#!/usr/bin/env python3
"""Minimal isolated Docker tool runner (stdlib only).

JSON contract:
  stdin:  {"tool_name": "...", "inputs": {...}}
  stdout: {"ok": true, "result": ...} | {"ok": false, "error": "..."}

Tool resolution uses TOOL_RUNNER_REGISTRY_JSON mapping tool_name -> "module:function".
Host-mounted implementation files live under /app/mounted_tools (on PYTHONPATH).
"""

from __future__ import annotations

import importlib
import json
import os
import sys
from typing import Any, Callable

MOUNTED_TOOLS_DIR = "/app/mounted_tools"


def _ensure_mounted_tools_path() -> None:
    if os.path.isdir(MOUNTED_TOOLS_DIR) and MOUNTED_TOOLS_DIR not in sys.path:
        sys.path.insert(0, MOUNTED_TOOLS_DIR)


def _load_registry() -> dict[str, str]:
    raw = os.environ.get("TOOL_RUNNER_REGISTRY_JSON", "").strip()
    if not raw:
        raise ValueError("TOOL_RUNNER_REGISTRY_JSON is required")
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError("TOOL_RUNNER_REGISTRY_JSON must decode to an object")
    return {str(k): str(v) for k, v in parsed.items()}


def _resolve_callable(import_path: str) -> Callable[..., Any]:
    module_name, separator, func_name = import_path.partition(":")
    if not separator:
        raise ValueError(f"invalid import path (expected module:function): {import_path}")
    module = importlib.import_module(module_name)
    candidate = getattr(module, func_name, None)
    if candidate is None or not callable(candidate):
        raise ValueError(f"callable not found: {import_path}")
    return candidate


def main() -> int:
    _ensure_mounted_tools_path()
    try:
        payload = json.loads(sys.stdin.read() or "{}")
        if not isinstance(payload, dict):
            raise ValueError("payload must be an object")
        tool_name = str(payload.get("tool_name", "")).strip()
        inputs = payload.get("inputs", {})
        if not tool_name:
            raise ValueError("payload.tool_name is required")
        if not isinstance(inputs, dict):
            raise ValueError("payload.inputs must be an object")
        registry = _load_registry()
        import_path = registry.get(tool_name)
        if not import_path:
            raise ValueError(f"tool not configured in runner registry: {tool_name}")
        tool_fn = _resolve_callable(import_path)
        result = tool_fn(**inputs)
        sys.stdout.write(json.dumps({"ok": True, "result": result}))
        return 0
    except Exception as exc:  # pragma: no cover - command line safety net
        sys.stdout.write(json.dumps({"ok": False, "error": str(exc)}))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
