from __future__ import annotations

from typing import Any


def concat_text(inputs: dict[str, Any]) -> dict[str, Any]:
    left = str(inputs.get("left", ""))
    right = str(inputs.get("right", ""))
    return {"text": f"{left}{right}"}


def uppercase_text(inputs: dict[str, Any]) -> dict[str, Any]:
    text = str(inputs.get("text", ""))
    return {"text": text.upper()}
