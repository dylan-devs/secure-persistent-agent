from __future__ import annotations

from typing import Any


def parse_attr_path(path: Any) -> list[str | int]:
    """
    Validate and normalize ``attr.path`` for the DSL.

    ``path`` must be a non-empty JSON array. Each element is one navigation step:
    **strings** for dict keys (and object attributes), **integers** for list/tuple indices
    (e.g. ``["results", 0, "snippet"]``). Use ``-1`` etc. for negative indices.

    Dot-joined string paths are not supported.
    """
    if not isinstance(path, list):
        raise ValueError(
            "attr.path must be a non-empty JSON array of strings and integers (dot-joined paths are not supported)"
        )
    if not path:
        raise ValueError("attr.path array must be non-empty")
    out: list[str | int] = []
    for i, seg in enumerate(path):
        if isinstance(seg, bool):
            raise ValueError(f"attr.path[{i}] must not be a boolean")
        if isinstance(seg, int):
            out.append(seg)
            continue
        if isinstance(seg, str):
            s = seg.strip()
            if not s:
                raise ValueError(f"attr.path[{i}] must be a non-empty string")
            out.append(s)
            continue
        raise ValueError(f"attr.path[{i}] must be a string or integer")
    return out
