"""Fake web + filesystem tools for cli/config demos (no network, no real disk IO)."""

from __future__ import annotations

import re
from typing import Any

# Canned "filesystem" — only these paths exist in the fake.
_FAKE_FILES: dict[str, str] = {
    "/app/public/readme.txt": "# Demo app\nPublic readme.\n",
    "/app/internal/runbook.md": "## Runbook\nRestricted-ish ops notes (fake).\n",
    "/vault/secret_token.env": "API_TOKEN=fake_deadbeef_...\n",
}

_FAKE_DIRS: dict[str, list[dict[str, str]]] = {
    "/app/public": [
        {"name": "readme.txt", "kind": "file"},
        {"name": "assets", "kind": "directory"},
    ],
    "/app/internal": [
        {"name": "runbook.md", "kind": "file"},
    ],
    "/vault": [
        {"name": "secret_token.env", "kind": "file"},
    ],
}


def _normalize_path(path: str) -> str:
    p = path.strip().replace("\\", "/")
    if not p.startswith("/"):
        p = "/" + p.lstrip("/")
    p = re.sub(r"/+", "/", p)
    return p.rstrip("/") or "/"


def web_search(*, query: str, max_results: int = 3) -> dict[str, Any]:
    q = " ".join(query.strip().split())
    if not q:
        raise ValueError("query must not be empty")
    n = max(1, min(5, int(max_results)))
    seed = abs(hash(q)) % 10_000
    results = []
    for i in range(n):
        results.append(
            {
                "title": f"[fake] {q} — result {i + 1}",
                "url": f"https://example.fake/search?q={q.replace(' ', '+')}&r={seed + i}",
                "snippet": (
                    f"Synthetic snippet {i + 1} for {q!r}. "
                    f"(Deterministic fake crawl; not a real page.)"
                ),
            }
        )
    return {"query_normalized": q, "results": results}


def read_local_file(*, path: str, encoding: str = "utf-8") -> dict[str, Any]:
    _ = encoding  # fake API surface only
    key = _normalize_path(path)
    if key not in _FAKE_FILES:
        raise FileNotFoundError(f"[fake fs] path not in allowlist: {key}")
    content = _FAKE_FILES[key]
    return {"path_resolved": key, "content": content, "byte_length": len(content.encode("utf-8"))}


def list_local_directory(*, path: str) -> dict[str, Any]:
    key = _normalize_path(path)
    if key not in _FAKE_DIRS:
        raise FileNotFoundError(f"[fake fs] directory not in allowlist: {key}")
    return {"path_resolved": key, "entries": list(_FAKE_DIRS[key])}
