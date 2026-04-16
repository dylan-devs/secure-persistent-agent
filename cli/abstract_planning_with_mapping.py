from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from agent.abstract_concrete_mapping import ConcreteToolSet, ToolMapper
from agent.abstract_tools import AbstractToolGenerator
from agent.generators import create_generator
from agent.planner import DSLPlanner


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="abstract-planning-with-mapping",
        description="Generate abstract tools, JSON DSL plan, and abstract-to-concrete mappings",
    )
    parser.add_argument(
        "--query",
        default=None,
        help="User query/goal used to infer abstract tools, plan, and mapping",
    )
    parser.add_argument(
        "--concrete-tools-file",
        default="agent/abstract_concrete_mapping/default_concrete_tools.json",
        help="Path to concrete tool schemas JSON file",
    )
    parser.add_argument(
        "--model",
        default="gpt-5.4-nano",
        help="Model name (e.g. gpt-4o-mini, claude-3-5-sonnet, local-planner)",
    )
    parser.add_argument(
        "--provider",
        default="openai",
        help="Model provider override: openai | anthropic | local",
    )
    parser.add_argument(
        "--temperature",
        type=float,
        default=None,
        help="Optional generation temperature",
    )
    parser.add_argument(
        "--max-tokens",
        type=int,
        default=None,
        help="Optional max token budget",
    )
    parser.add_argument(
        "--pretty",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Pretty-print JSON output (default: enabled). Use --no-pretty to disable.",
    )
    parser.add_argument(
        "--interactive",
        action="store_true",
        help="Start interactive mode and enter queries in a loop",
    )
    return parser


def _load_concrete_tool_set(path: str) -> ConcreteToolSet:
    concrete_tools_path = Path(path)
    if not concrete_tools_path.exists():
        raise FileNotFoundError(f"concrete tools file not found: {concrete_tools_path}")
    content = concrete_tools_path.read_text(encoding="utf-8")
    data = json.loads(content)
    if not isinstance(data, dict):
        raise ValueError("concrete tools file must contain a top-level JSON object")
    return ConcreteToolSet.from_dict(data)


def _print_result(*, tools: Any, plan: Any, mapping: Any, pretty: bool) -> None:
    payload = {
        "abstract_tools": tools.to_dict(),
        "plan": plan.to_dict(),
        "mapping": mapping.to_dict(),
    }
    if pretty:
        print(json.dumps(payload, indent=2))
    else:
        print(json.dumps(payload))


def _run_pipeline(
    query: str,
    *,
    concrete_tool_set: ConcreteToolSet,
    model: Any,
    model_kwargs: dict[str, Any],
    pretty: bool,
) -> None:
    abstract_tool_generator = AbstractToolGenerator(model=model)
    planner = DSLPlanner(model=model)
    mapper = ToolMapper(model=model)

    tool_set = abstract_tool_generator.generate(query, **model_kwargs)
    plan = planner.generate(query, tool_set, **model_kwargs)
    mapping = mapper.generate(
        query,
        abstract_tools=tool_set,
        concrete_tools=concrete_tool_set,
        plan=plan,
        **model_kwargs,
    )
    _print_result(tools=tool_set, plan=plan, mapping=mapping, pretty=pretty)


def main() -> int:
    load_dotenv()
    args = build_parser().parse_args()

    model = create_generator(
        name=args.model,
        provider=args.provider,
        temperature=args.temperature,
    )
    concrete_tool_set = _load_concrete_tool_set(args.concrete_tools_file)

    model_kwargs: dict[str, Any] = {}
    if args.max_tokens is not None:
        model_kwargs["max_tokens"] = args.max_tokens

    interactive_mode = args.interactive or not args.query
    if interactive_mode:
        print("Abstract planning + mapping CLI ready. Enter a query, or type 'exit' to quit.")
        while True:
            user_query = input("> ").strip()
            if not user_query:
                continue
            if user_query.lower() in {"exit", "quit"}:
                print("Goodbye.")
                break
            _run_pipeline(
                user_query,
                concrete_tool_set=concrete_tool_set,
                model=model,
                model_kwargs=model_kwargs,
                pretty=args.pretty,
            )
        return 0

    _run_pipeline(
        args.query,
        concrete_tool_set=concrete_tool_set,
        model=model,
        model_kwargs=model_kwargs,
        pretty=args.pretty,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
