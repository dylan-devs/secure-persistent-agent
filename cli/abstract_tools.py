from __future__ import annotations

import argparse
import json
from typing import Any

from dotenv import load_dotenv

from agent.abstract_tools import AbstractToolGenerator
from agent.generators import create_generator


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="abstract-tools",
        description="CLI for abstract tool schema generation",
    )
    parser.add_argument(
        "--query",
        default=None,
        help="User query/goal used to infer abstract tool schemas",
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


def _print_tool_set(tool_set: Any, pretty: bool) -> None:
    if pretty:
        print(json.dumps(tool_set.to_dict(), indent=2))
    else:
        print(json.dumps(tool_set.to_dict()))


def main() -> int:
    load_dotenv()
    args = build_parser().parse_args()

    model = create_generator(
        name=args.model,
        provider=args.provider,
        temperature=args.temperature,
    )
    generator = AbstractToolGenerator(model=model)

    model_kwargs: dict[str, Any] = {}
    if args.max_tokens is not None:
        model_kwargs["max_tokens"] = args.max_tokens

    interactive_mode = args.interactive or not args.query
    if interactive_mode:
        print("Abstract tools CLI ready. Enter a query, or type 'exit' to quit.")
        while True:
            user_query = input("> ").strip()
            if not user_query:
                continue
            if user_query.lower() in {"exit", "quit"}:
                print("Goodbye.")
                break
            tool_set = generator.generate(user_query, **model_kwargs)
            _print_tool_set(tool_set, pretty=args.pretty)
        return 0

    tool_set = generator.generate(args.query, **model_kwargs)
    _print_tool_set(tool_set, pretty=args.pretty)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
