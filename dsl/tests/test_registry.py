from __future__ import annotations

import subprocess

import pytest

from dsl.registry import DockerRunner, PolicyDispatchRunner
from dsl.types import ToolExecutionConfig


def test_docker_runner_maps_non_zero_exit_to_runtime_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_run(command, *, input, text, capture_output, timeout, check):
        class Completed:
            returncode = 2
            stdout = ""
            stderr = "container failed"

        return Completed()

    monkeypatch.setattr("dsl.registry.subprocess.run", fake_run)

    with pytest.raises(RuntimeError) as exc_info:
        DockerRunner(image="example/tool-runner:latest").run("concat_text", {"left": "a"})

    assert "exit code 2" in str(exc_info.value)
    assert "container failed" in str(exc_info.value)


def test_docker_runner_maps_timeout_to_runtime_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_run(command, *, input, text, capture_output, timeout, check):
        raise subprocess.TimeoutExpired(cmd=command, timeout=timeout)

    monkeypatch.setattr("dsl.registry.subprocess.run", fake_run)

    with pytest.raises(RuntimeError) as exc_info:
        DockerRunner(image="example/tool-runner:latest", timeout_sec=3).run("concat_text", {})

    assert "timed out after 3s" in str(exc_info.value)


def test_docker_runner_maps_invalid_json_to_runtime_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_run(command, *, input, text, capture_output, timeout, check):
        class Completed:
            returncode = 0
            stdout = "not json"
            stderr = ""

        return Completed()

    monkeypatch.setattr("dsl.registry.subprocess.run", fake_run)

    with pytest.raises(RuntimeError) as exc_info:
        DockerRunner(image="example/tool-runner:latest").run("concat_text", {})

    assert "invalid JSON" in str(exc_info.value)


def test_policy_dispatch_runner_uses_in_process_for_default_policy() -> None:
    runner = PolicyDispatchRunner(
        tools={"concat_text": lambda *, left="a", right="b": {"text": f"{left}{right}"}},
        policies={},
    )
    assert runner.run("concat_text", {"left": "hi ", "right": "there"}) == {"text": "hi there"}


def test_policy_dispatch_runner_uses_docker_policy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[list[str]] = []

    def fake_run(command, *, input, text, capture_output, timeout, check):
        calls.append(command)

        class Completed:
            returncode = 0
            stdout = '{"ok": true, "result": {"ok": true}}'
            stderr = ""

        return Completed()

    monkeypatch.setattr("dsl.registry.subprocess.run", fake_run)
    runner = PolicyDispatchRunner(
        tools={"concat_text": lambda *, left="", right="": {"text": left + right}},
        policies={
            "concat_text": ToolExecutionConfig(
                mode="docker",
                image="example/tool-runner:latest",
                timeout_sec=9,
                network="bridge",
            )
        },
    )
    assert runner.run("concat_text", {"left": "a", "right": "b"}) == {"ok": True}
    assert calls[0][-1] == "example/tool-runner:latest"
