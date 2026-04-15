from __future__ import annotations

from typing import Any


def concat_text(left: Any = "", right: Any = "") -> dict[str, Any]:
    left = str(left)
    right = str(right)
    return {"text": f"{left}{right}"}


def uppercase_text(text: Any = "") -> dict[str, Any]:
    text = str(text)
    return {"text": text.upper()}
