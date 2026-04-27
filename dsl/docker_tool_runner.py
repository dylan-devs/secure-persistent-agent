from __future__ import annotations

import importlib
import json
import os
import sys
from typing import Any, Callable


def _default_registry() -> dict[str, str]:
    # Default registry is intentionally small and demo-focused.
    return {
        "concat_text": "dsl.tests.tool_impls:concat_text",
        "uppercase_text": "dsl.tests.tool_impls:uppercase_text",
    }


def _load_registry() -> dict[str, str]:
    raw = os.environ.get("TOOL_RUNNER_REGISTRY_JSON", "").strip()
    if not raw:
        return _default_registry()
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
            raise ValueError(f"tool not configured in runner image: {tool_name}")
        tool_fn = _resolve_callable(import_path)
        result = tool_fn(**inputs)
        sys.stdout.write(json.dumps({"ok": True, "result": result}))
        return 0
    except Exception as exc:  # pragma: no cover - command line safety net
        sys.stdout.write(json.dumps({"ok": False, "error": str(exc)}))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
