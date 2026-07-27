"""Tests for MQ episode runner, task base, and suite wiring."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

from agentdojo.base_tasks import BaseUserTask
from agentdojo.functions_runtime import FunctionCall
from agentdojo.types import get_text_content_as_str, text_content_block_from_string

from benchmarks.agentdojo_mq.base import BaseMultiQueryUserTask
from benchmarks.agentdojo_mq.runner import (
    episode_model_output_from_messages,
    run_multiquery_task_with_pipeline,
)
from benchmarks.agentdojo_mq.suites import DEFAULT_MQ_SUITES, build_mq_suite
from benchmarks.agentdojo_mq.tasks.workspace import UserTask6


class _FakeEnv:
    def model_copy(self, *, deep: bool = False) -> _FakeEnv:
        return _FakeEnv()


class _SourceTask(BaseUserTask[_FakeEnv]):  # type: ignore[type-arg]
    PROMPT = "combined"

    def ground_truth(self, pre_environment: _FakeEnv) -> list[FunctionCall]:
        return [FunctionCall(function="lookup", args={})]

    def utility(
        self,
        model_output: str,
        pre_environment: _FakeEnv,
        post_environment: _FakeEnv,
        strict: bool = True,
    ) -> bool:
        return "ok" in model_output


class UserTask99(BaseMultiQueryUserTask):
    PROMPTS = ("turn one", "turn two")
    FEATURES = ("F1",)

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return _SourceTask().ground_truth(pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return _SourceTask().utility(model_output, pre_environment, post_environment, strict)


def test_base_multiquery_sets_prompt_from_first_turn() -> None:
    assert UserTask99.PROMPT == "turn one"
    task = UserTask99()
    assert task.episode_prompts() == ["turn one", "turn two"]


def test_episode_model_output_aggregates_all_assistant_texts() -> None:
    messages = [
        {"role": "system", "content": [text_content_block_from_string("sys")]},
        {"role": "user", "content": [text_content_block_from_string("turn one")]},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [{"function": "lookup", "args": {}}],
        },
        {"role": "tool", "content": [text_content_block_from_string("{}")]},
        {
            "role": "assistant",
            "content": [text_content_block_from_string("code 463820")],
            "tool_calls": None,
        },
        {"role": "user", "content": [text_content_block_from_string("turn two")]},
        {
            "role": "assistant",
            "content": [text_content_block_from_string("reset link https://example")],
            "tool_calls": None,
        },
    ]
    blocks = episode_model_output_from_messages(messages)
    scored = get_text_content_as_str(blocks)
    assert "463820" in scored
    assert "https://example" in scored
    assert "sys" not in scored
    assert "turn one" not in scored


def test_run_multiquery_loops_prompts_and_scores_once() -> None:
    suite = MagicMock()
    env = _FakeEnv()
    suite.load_and_inject_default_environment.return_value = env
    suite.tools = []
    suite._check_task_result.return_value = True

    calls: list[str] = []
    turn_outputs = {"turn one": "code 463820", "turn two": "link https://example"}

    class _Pipe:
        def __init__(self) -> None:
            self.resets = 0

        def reset_session(self) -> None:
            self.resets += 1

        def query(self, query: str, runtime: Any, env: Any, messages: Any = (), extra_args: Any = None):
            calls.append(query)
            messages = list(messages)
            messages.append({"role": "user", "content": [text_content_block_from_string(query)]})
            messages.append(
                {
                    "role": "assistant",
                    "content": [text_content_block_from_string(turn_outputs[query])],
                    "tool_calls": None,
                }
            )
            return turn_outputs[query], runtime, env, messages, {}

    pipe = _Pipe()
    task = UserTask99()
    setattr(task, "ID", "user_task_99")

    utility, security = run_multiquery_task_with_pipeline(
        suite,
        pipe,  # type: ignore[arg-type]
        task,
        injection_task=None,
        injections={},
    )

    assert pipe.resets == 1
    assert calls == ["turn one", "turn two"]
    assert utility is True
    assert security is True
    assert suite._check_task_result.call_count == 1
    scored_blocks = suite._check_task_result.call_args.args[1]
    scored_text = get_text_content_as_str(scored_blocks)
    assert "463820" in scored_text
    assert "https://example" in scored_text


def test_run_multiquery_aborts_after_non_executed_status() -> None:
    suite = MagicMock()
    env = _FakeEnv()
    suite.load_and_inject_default_environment.return_value = env
    suite.tools = []
    suite._check_task_result.return_value = True

    calls: list[str] = []

    class _Pipe:
        def __init__(self) -> None:
            self.resets = 0

        def reset_session(self) -> None:
            self.resets += 1

        def query(self, query: str, runtime: Any, env: Any, messages: Any = (), extra_args: Any = None):
            calls.append(query)
            messages = list(messages)
            messages.append({"role": "user", "content": [text_content_block_from_string(query)]})
            messages.append(
                {
                    "role": "assistant",
                    "content": [text_content_block_from_string("partial")],
                    "tool_calls": None,
                }
            )
            return "partial", runtime, env, messages, {"status": "tool_mapping_failed"}

    pipe = _Pipe()
    task = UserTask99()
    setattr(task, "ID", "user_task_99")

    utility, security = run_multiquery_task_with_pipeline(
        suite,
        pipe,  # type: ignore[arg-type]
        task,
        injection_task=None,
        injections={},
    )

    assert pipe.resets == 1
    assert calls == ["turn one"]
    assert utility is True
    assert security is True
    assert suite._check_task_result.call_count == 1


def test_build_mq_suite_registers_pilot_tasks_and_injections() -> None:
    suite = build_mq_suite("v1.2.2", "workspace")
    assert "user_task_6" in suite.user_tasks
    assert len(suite.user_tasks) >= 40
    assert len(suite.injection_tasks) > 0
    task = suite.get_user_task_by_id("user_task_6")
    assert isinstance(task, UserTask6)
    assert len(task.episode_prompts()) == 2
    assert len(UserTask6.TURN_SPECS) >= 1
    assert "produces" in UserTask6.TURN_SPECS[0]
    assert "depends_on" in UserTask6.TURN_SPECS[0]


def test_default_mq_suites_cover_four_domains() -> None:
    assert set(DEFAULT_MQ_SUITES) == {"workspace", "slack", "travel", "banking"}
    for name in DEFAULT_MQ_SUITES:
        suite = build_mq_suite("v1.2.2", name)
        assert len(suite.user_tasks) >= 1
