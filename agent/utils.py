from __future__ import annotations

import json
from typing import Any


def parse_json_response(raw: str) -> dict[str, Any]:
    """Strip an optional markdown code fence then parse and return a JSON object.

    Raises ValueError for empty responses, non-JSON text, and non-object JSON values.
    """
    cleaned = raw.strip()
    if not cleaned:
        raise ValueError("model returned an empty response")

    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:].strip()

    decoder = json.JSONDecoder()
    try:
        data, _end = decoder.raw_decode(cleaned)
    except json.JSONDecodeError as exc:
        raise ValueError("model response is not valid JSON") from exc

    if not isinstance(data, dict):
        raise ValueError("model response JSON must be an object")

    return data
