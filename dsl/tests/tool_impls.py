from __future__ import annotations

from typing import Any


def concat_text(*, left: Any = "", right: Any = "") -> dict[str, Any]:
    return {"text": f"{left}{right}"}


def uppercase_text(*, text: Any = "") -> dict[str, Any]:
    return {"text": f"{str(text).upper()}"}
