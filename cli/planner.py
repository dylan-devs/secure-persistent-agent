from __future__ import annotations

import argparse
import json
from typing import Any

from dotenv import load_dotenv

from agent.abstract_tools import AbstractToolGenerator
from agent.generators import create_generator
from agent.planner import DSLPlanner


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="plan-with-abstract-tools",
        description="Generate abstract tools and a JSON DSL plan",
    )
    parser.add_argument(
        "--query",
        default=None,
        help="User query/goal used to infer abstract tools and build a plan",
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


def _print_result(*, tools: Any, plan: Any, pretty: bool) -> None:
    payload = {
        "abstract_tools": tools.to_dict(),
        "plan": plan.to_dict(),
    }
    if pretty:
        print(json.dumps(payload, indent=2))
    else:
        print(json.dumps(payload))


def _run_pipeline(query: str, *, model: Any, model_kwargs: dict[str, Any], pretty: bool) -> None:
    abstract_tool_generator = AbstractToolGenerator(model=model)
    planner = DSLPlanner(model=model)
    tool_set = abstract_tool_generator.generate(query, **model_kwargs)
    plan = planner.generate(query, tool_set, **model_kwargs)
    _print_result(tools=tool_set, plan=plan, pretty=pretty)


def main() -> int:
    load_dotenv()
    args = build_parser().parse_args()

    model = create_generator(
        name=args.model,
        provider=args.provider,
        temperature=args.temperature,
    )

    model_kwargs: dict[str, Any] = {}
    if args.max_tokens is not None:
        model_kwargs["max_tokens"] = args.max_tokens

    interactive_mode = args.interactive or not args.query
    if interactive_mode:
        print("Planner CLI ready. Enter a query, or type 'exit' to quit.")
        while True:
            user_query = input("> ").strip()
            if not user_query:
                continue
            if user_query.lower() in {"exit", "quit"}:
                print("Goodbye.")
                break
            _run_pipeline(
                user_query,
                model=model,
                model_kwargs=model_kwargs,
                pretty=args.pretty,
            )
        return 0

    _run_pipeline(
        args.query,
        model=model,
        model_kwargs=model_kwargs,
        pretty=args.pretty,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
