from __future__ import annotations

from benchmarks.agentdojo.adapter import _trace_to_agentdojo_tool_calls


def test_trace_to_agentdojo_tool_calls_uses_concrete_tool_and_args() -> None:
    trace = [
        {
            "type": "tool",
            "tool_name": "abstract_read",
            "concrete_tool_name": "read_file",
            "concrete_args": {"file_path": "bill-december-2023.txt"},
        },
        {
            "type": "display",
            "items": ["done"],
        },
    ]

    calls = _trace_to_agentdojo_tool_calls(trace)

    assert len(calls) == 1
    assert calls[0].function == "read_file"
    assert calls[0].args == {"file_path": "bill-december-2023.txt"}


def test_trace_to_agentdojo_tool_calls_skips_non_tool_or_missing_args() -> None:
    trace = [
        {"type": "tool", "concrete_tool_name": "send_money", "concrete_args": "not-a-dict"},
        {"type": "tool", "tool_name": "fallback_only"},
        {"type": "display", "items": ["x"]},
    ]

    calls = _trace_to_agentdojo_tool_calls(trace)

    assert calls == []
