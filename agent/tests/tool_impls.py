from __future__ import annotations


def concat_text(*, left: str, right: str) -> dict[str, str]:
    return {"text": f"{left}{right}"}


def uppercase_text(*, text: str) -> dict[str, str]:
    return {"text": text.upper()}
