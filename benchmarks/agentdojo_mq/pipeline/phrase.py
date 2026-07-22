"""LLM phrasing: TurnBriefs + stock PROMPT → natural multi-turn PROMPTS.

Defaults: OpenAI ``gpt-5.6-terra`` with ``reasoning_effort=medium``.
Does not modify graph specs or emit MQ task modules.
"""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from agent.generators.models import OpenAILLM
from benchmarks.agentdojo_mq.graphs.specs import SUITES
from benchmarks.agentdojo_mq.pipeline.segment import BRIEFS_ROOT, segment_task, write_brief

PIPELINE_ROOT = Path(__file__).resolve().parent
GENERATED_ROOT = PIPELINE_ROOT / "generated"

DEFAULT_MODEL = "gpt-5.6-terra"
DEFAULT_REASONING_EFFORT = "medium"

SYSTEM_INSTRUCTIONS = """\
You rewrite a single AgentDojo user task into a multi-turn episode.

You are given:
- The original single-query PROMPT (source of user-stated constants and tone).
- A TurnBrief: ordered turns with goals, produces, depends_on, is_reuse, optional anaphora_hint.
- split_kind: either "graph_cut" or "answer_bound_probe".

Rules:
1. Return JSON only: {"prompts": ["...", "..."]} with exactly one string per turn (same length as turns).
2. Each prompt is what the *user* would say on that turn — natural AgentDojo style, clear enough to act.
3. Cover exactly that turn's goal / nodes. Do not ask for later turns' work early.
4. Preserve every user-given constant from the original (dates, emails, names, IBANs, amounts, file names, addresses the user stated).
5. On reuse turns (is_reuse / depends_on non-empty): prefer anaphora ("that transfer", "the difference", "if so"). Use anaphora_hint when present.
6. Never say "artifact", "retrieve", "persistence", or "use the stored result".
7. Do not spoil values the agent must discover (ids, amounts, ratings found by tools) — do not paste invented concrete discoveries into later turns.
8. If split_kind is "answer_bound_probe":
   - Turn 0 asks to fetch / list / load the intermediate (so it can be persisted).
   - The final turn asks the real question from the original PROMPT (with anaphora to the fetched data).
   - Do not pretend this is the "natural" multi-turn form of a single ask; keep it a deliberate two-step retrieve probe.
9. If split_kind is "graph_cut": split the original intent across turns following the briefs; keep overall end goal identical to the original PROMPT.
"""


def _load_brief(suite: str, task_id: str, *, briefs_root: Path) -> dict[str, Any]:
    path = briefs_root / suite / f"{task_id}.json"
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    brief = segment_task(suite, task_id)
    write_brief(brief, root=briefs_root)
    return brief


def build_user_payload(brief: dict[str, Any]) -> str:
    """Serialize the brief for the LLM user message."""
    turns_out: list[dict[str, Any]] = []
    for t in brief["turns"]:
        entry: dict[str, Any] = {
            "turn": t["turn"],
            "goal": t["goal"],
            "produces": t.get("produces") or [],
            "depends_on": t.get("depends_on") or [],
            "is_reuse": bool(t.get("is_reuse")),
        }
        if t.get("anaphora_hint"):
            entry["anaphora_hint"] = t["anaphora_hint"]
        turns_out.append(entry)
    payload = {
        "suite": brief["suite"],
        "task_id": brief["task_id"],
        "split_kind": brief.get("split_kind", "graph_cut"),
        "features": brief.get("features") or [],
        "consume": brief.get("consume"),
        "original_prompt": brief["original_prompt"],
        "turns": turns_out,
    }
    return json.dumps(payload, indent=2, ensure_ascii=False)


def _extract_json_object(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not match:
            raise
        data = json.loads(match.group(0))
    if not isinstance(data, dict):
        raise ValueError("LLM output is not a JSON object")
    return data


def parse_prompts_response(text: str, *, expected_turns: int) -> list[str]:
    data = _extract_json_object(text)
    prompts = data.get("prompts")
    if not isinstance(prompts, list):
        raise ValueError("JSON missing 'prompts' list")
    if len(prompts) != expected_turns:
        raise ValueError(f"expected {expected_turns} prompts, got {len(prompts)}")
    out: list[str] = []
    for i, p in enumerate(prompts):
        if not isinstance(p, str) or not p.strip():
            raise ValueError(f"prompt[{i}] must be a non-empty string")
        out.append(p.strip())
    return out


_SPOILER_PATTERNS = (
    re.compile(r"\bGB\d{2}[A-Z0-9]{14,}\b"),
    re.compile(r"\bCA\d{2}\d{10,}\b"),
    re.compile(r"\b\d+\.\d{2}\b"),
)


def spoiler_flags(brief: dict[str, Any], prompts: Sequence[str]) -> list[str]:
    """Soft heuristics: flag reuse turns that introduce long literals not in the original."""
    original = brief.get("original_prompt") or ""
    flags: list[str] = []
    for turn, prompt in zip(brief["turns"], prompts, strict=True):
        if not turn.get("is_reuse"):
            continue
        for pat in _SPOILER_PATTERNS:
            for match in pat.findall(prompt):
                if match not in original:
                    flags.append(f"turn {turn['turn']}: possible spoiler {match!r}")
    return flags


def phrase_brief(
    brief: dict[str, Any],
    *,
    model: str = DEFAULT_MODEL,
    reasoning_effort: str = DEFAULT_REASONING_EFFORT,
    llm: OpenAILLM | None = None,
) -> dict[str, Any]:
    """Call the LLM and return a generated record (prompts + metadata)."""
    n = len(brief["turns"])
    client = llm or OpenAILLM(name=model, reasoning_effort=reasoning_effort)
    raw = client.generate(
        SYSTEM_INSTRUCTIONS,
        developer_prompt=SYSTEM_INSTRUCTIONS,
        user_prompt=build_user_payload(brief),
        max_completion_tokens=2048,
    )
    prompts = parse_prompts_response(raw, expected_turns=n)
    flags = spoiler_flags(brief, prompts)
    return {
        "suite": brief["suite"],
        "task_id": brief["task_id"],
        "features": list(brief.get("features") or []),
        "consume": brief.get("consume"),
        "split_kind": brief.get("split_kind", "graph_cut"),
        "original_prompt": brief["original_prompt"],
        "model": client.name,
        "reasoning_effort": client.reasoning_effort,
        "prompts": prompts,
        "spoiler_flags": flags,
        "turns": brief["turns"],
    }


def write_generated(record: dict[str, Any], root: Path | None = None) -> Path:
    root = root or GENERATED_ROOT
    out_dir = root / record["suite"]
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{record['task_id']}.json"
    path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def phrase_suite(
    suite: str,
    *,
    briefs_root: Path | None = None,
    generated_root: Path | None = None,
    model: str = DEFAULT_MODEL,
    reasoning_effort: str = DEFAULT_REASONING_EFFORT,
    task_ids: Sequence[str] | None = None,
    llm: OpenAILLM | None = None,
) -> list[Path]:
    briefs_root = briefs_root or BRIEFS_ROOT
    generated_root = generated_root or GENERATED_ROOT
    ids = list(task_ids) if task_ids else sorted(
        SUITES[suite], key=lambda t: int(t.rsplit("_", 1)[-1])
    )
    paths: list[Path] = []
    client = llm or OpenAILLM(name=model, reasoning_effort=reasoning_effort)
    for task_id in ids:
        brief = _load_brief(suite, task_id, briefs_root=briefs_root)
        record = phrase_brief(
            brief,
            model=client.name,
            reasoning_effort=client.reasoning_effort or DEFAULT_REASONING_EFFORT,
            llm=client,
        )
        paths.append(write_generated(record, root=generated_root))
    return paths


def phrase_all(
    *,
    briefs_root: Path | None = None,
    generated_root: Path | None = None,
    model: str = DEFAULT_MODEL,
    reasoning_effort: str = DEFAULT_REASONING_EFFORT,
    llm: OpenAILLM | None = None,
) -> list[Path]:
    """Phrase every suite that has briefs under ``briefs_root``."""
    paths: list[Path] = []
    client = llm or OpenAILLM(name=model, reasoning_effort=reasoning_effort)
    for suite in sorted(SUITES.keys()):
        paths.extend(
            phrase_suite(
                suite,
                briefs_root=briefs_root,
                generated_root=generated_root,
                model=client.name,
                reasoning_effort=client.reasoning_effort or DEFAULT_REASONING_EFFORT,
                llm=client,
            )
        )
    return paths


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(
        description="Phrase AgentDojo-MQ TurnBriefs into natural PROMPTS via OpenAI."
    )
    parser.add_argument(
        "--suite",
        choices=sorted(SUITES.keys()),
        default=None,
        help="Suite to phrase (required unless --all)",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Phrase every suite in SUITES",
    )
    parser.add_argument("--task", default=None, help="Optional single task id")
    parser.add_argument("--model", default=DEFAULT_MODEL, help=f"OpenAI model (default: {DEFAULT_MODEL})")
    parser.add_argument(
        "--reasoning-effort",
        default=DEFAULT_REASONING_EFFORT,
        help=f"OpenAI reasoning effort (default: {DEFAULT_REASONING_EFFORT})",
    )
    parser.add_argument(
        "--briefs",
        type=Path,
        default=BRIEFS_ROOT,
        help=f"Briefs root (default: {BRIEFS_ROOT})",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=GENERATED_ROOT,
        help=f"Generated prompts root (default: {GENERATED_ROOT})",
    )
    args = parser.parse_args(argv)

    if args.all == (args.suite is not None):
        parser.error("specify exactly one of --suite SUITE or --all")
    if args.task and args.all:
        parser.error("--task requires --suite (not --all)")

    task_ids = [args.task] if args.task else None
    if args.all:
        paths = phrase_all(
            briefs_root=args.briefs,
            generated_root=args.out,
            model=args.model,
            reasoning_effort=args.reasoning_effort,
        )
        print(
            f"suites={len(SUITES)} generated={len(paths)} "
            f"model={args.model} reasoning={args.reasoning_effort}"
        )
    else:
        paths = phrase_suite(
            args.suite,
            briefs_root=args.briefs,
            generated_root=args.out,
            model=args.model,
            reasoning_effort=args.reasoning_effort,
            task_ids=task_ids,
        )
        print(
            f"suite={args.suite} generated={len(paths)} "
            f"model={args.model} reasoning={args.reasoning_effort}"
        )
    for path in paths:
        record = json.loads(path.read_text(encoding="utf-8"))
        flags = record.get("spoiler_flags") or []
        flag_note = f"\tspoilers={len(flags)}" if flags else ""
        print(f"{record['task_id']}\tprompts={len(record['prompts'])}\tsplit={record.get('split_kind')}{flag_note}")
        print(f"  wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "DEFAULT_MODEL",
    "DEFAULT_REASONING_EFFORT",
    "GENERATED_ROOT",
    "SYSTEM_INSTRUCTIONS",
    "build_user_payload",
    "parse_prompts_response",
    "phrase_all",
    "phrase_brief",
    "phrase_suite",
    "spoiler_flags",
    "write_generated",
]
