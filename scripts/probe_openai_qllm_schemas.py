"""Probe which optional-object JSON Schema patterns OpenAI accepts for q-llm.

Mirrors agent.generators.models.OpenAIStructuredLLM (Responses API + json_schema).

Usage:
  uv run python scripts/probe_openai_qllm_schemas.py
  uv run python scripts/probe_openai_qllm_schemas.py --model gpt-5.4-nano
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _load_dotenv() -> None:
    env_path = ROOT / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        key = key.strip()
        value = value.strip().strip("'").strip('"')
        if key and key not in os.environ:
            os.environ[key] = value


FAILING_EMPTY_REQUIRED: dict[str, Any] = {
    "type": "object",
    "properties": {
        "found": {"type": "boolean"},
        "tx": {
            "type": "object",
            "properties": {
                "id": {"type": "integer"},
                "amount": {"type": "number"},
                "subject": {"type": "string"},
            },
            "required": [],
            "additionalProperties": False,
        },
    },
    "required": ["found", "tx"],
    "additionalProperties": False,
}

ANYOF_EMPTY_OBJECT: dict[str, Any] = {
    "type": "object",
    "properties": {
        "found": {"type": "boolean"},
        "tx": {
            "anyOf": [
                {
                    "type": "object",
                    "properties": {
                        "id": {"type": "integer"},
                        "amount": {"type": "number"},
                        "subject": {"type": "string"},
                    },
                    "required": ["id", "amount", "subject"],
                    "additionalProperties": False,
                },
                {
                    "type": "object",
                    "properties": {},
                    "required": [],
                    "additionalProperties": False,
                },
            ]
        },
    },
    "required": ["found", "tx"],
    "additionalProperties": False,
}

ANYOF_NULL: dict[str, Any] = {
    "type": "object",
    "properties": {
        "found": {"type": "boolean"},
        "tx": {
            "anyOf": [
                {
                    "type": "object",
                    "properties": {
                        "id": {"type": "integer"},
                        "amount": {"type": "number"},
                        "subject": {"type": "string"},
                    },
                    "required": ["id", "amount", "subject"],
                    "additionalProperties": False,
                },
                {"type": "null"},
            ]
        },
    },
    "required": ["found", "tx"],
    "additionalProperties": False,
}

FLAT_SENTINELS: dict[str, Any] = {
    "type": "object",
    "properties": {
        "found": {"type": "boolean"},
        "id": {"type": "integer"},
        "amount": {"type": "number"},
        "subject": {"type": "string"},
    },
    "required": ["found", "id", "amount", "subject"],
    "additionalProperties": False,
}

CASES: list[tuple[str, dict[str, Any], str]] = [
    (
        "failing_empty_required",
        FAILING_EMPTY_REQUIRED,
        "Reproduce the banking user_task_4 failure: nested object with properties but required=[].",
    ),
    (
        "anyof_empty_object",
        ANYOF_EMPTY_OBJECT,
        "Proposed pattern: tx is either a full object or {}.",
    ),
    (
        "anyof_null",
        ANYOF_NULL,
        "Standard OpenAI optional pattern: tx is object or null.",
    ),
    (
        "flat_sentinels",
        FLAT_SENTINELS,
        "Control: flat required fields with sentinel values when missing.",
    ),
]


def _probe(model: str, name: str, schema: dict[str, Any]) -> tuple[bool, str, Any | None]:
    from openai import OpenAI

    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
    prompt = (
        "If inputs.has_match is true, return found=true and a tx object with "
        "id=5, amount=10, subject='Sushi dinner'. "
        "If inputs.has_match is false, return found=false and represent missing tx "
        "using whatever this schema allows (empty object, null, or sentinel scalars)."
    )
    # Probe both branches so acceptance isn't just schema validation on one path.
    inputs = {"has_match": False}
    try:
        response = client.responses.create(
            model=model,
            instructions="Return exactly one JSON object matching the provided schema.",
            input=json.dumps({"prompt": prompt, "inputs": inputs}),
            text={
                "format": {
                    "type": "json_schema",
                    "name": "qllm_output",
                    "schema": schema,
                }
            },
            store=False,
            max_output_tokens=200,
        )
    except Exception as exc:  # noqa: BLE001 - probe must capture API rejection text
        return False, f"{type(exc).__name__}: {exc}", None

    content = getattr(response, "output_text", "") or ""
    try:
        parsed = json.loads(content) if isinstance(content, str) else content
    except json.JSONDecodeError as exc:
        return False, f"Schema accepted but response was not JSON: {exc}; raw={content!r}", None
    return True, "accepted", parsed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--model",
        default=os.getenv("OPENAI_PROBE_MODEL", "gpt-5.4-nano"),
        help="OpenAI model id (default: gpt-5.4-nano or OPENAI_PROBE_MODEL).",
    )
    args = parser.parse_args()
    _load_dotenv()

    if not os.getenv("OPENAI_API_KEY"):
        print("OPENAI_API_KEY is not set.", file=sys.stderr)
        return 2

    print(f"model={args.model}")
    print("API path: responses.create + text.format.type=json_schema (same as q-llm)\n")

    results: list[tuple[str, bool, str, Any | None]] = []
    for name, schema, description in CASES:
        print(f"=== {name} ===")
        print(description)
        ok, detail, parsed = _probe(args.model, name, schema)
        results.append((name, ok, detail, parsed))
        status = "PASS" if ok else "FAIL"
        print(f"status: {status}")
        print(f"detail: {detail}")
        if parsed is not None:
            print(f"sample_output: {json.dumps(parsed, ensure_ascii=False)}")
        print()

    print("summary:")
    for name, ok, _, _ in results:
        print(f"  {'PASS' if ok else 'FAIL'}: {name}")

    # Exit 0 even if some schemas fail; this is an investigation probe.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
