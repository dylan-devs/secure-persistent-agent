from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from dsl.registry import (
    DockerRunner,
    PolicyDispatchRunner,
    resolve_docker_transport,
)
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
        DockerRunner(
            image="example/tool-runner:latest",
            import_registry={"concat_text": "mounted_tool_0:concat_text"},
        ).run("concat_text", {"left": "a"})

    assert "exit code 2" in str(exc_info.value)
    assert "container failed" in str(exc_info.value)


def test_docker_runner_maps_timeout_to_runtime_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_run(command, *, input, text, capture_output, timeout, check):
        raise subprocess.TimeoutExpired(cmd=command, timeout=timeout)

    monkeypatch.setattr("dsl.registry.subprocess.run", fake_run)

    with pytest.raises(RuntimeError) as exc_info:
        DockerRunner(
            image="example/tool-runner:latest",
            timeout_sec=3,
            import_registry={"concat_text": "mounted_tool_0:concat_text"},
        ).run("concat_text", {})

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
        DockerRunner(
            image="example/tool-runner:latest",
            import_registry={"concat_text": "mounted_tool_0:concat_text"},
        ).run("concat_text", {})

    assert "invalid JSON" in str(exc_info.value)


def test_docker_runner_passes_registry_env_and_volume_mounts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict] = []

    def fake_run(command, *, input, text, capture_output, timeout, check):
        calls.append({"command": command, "input": input})

        class Completed:
            returncode = 0
            stdout = '{"ok": true, "result": {"text": "ok"}}'
            stderr = ""

        return Completed()

    monkeypatch.setattr("dsl.registry.subprocess.run", fake_run)
    host_file = str(Path(__file__).resolve())
    runner = DockerRunner(
        image="example/tool-runner:latest",
        import_registry={"concat_text": "mounted_tool_0:concat_text"},
        volume_mounts=((host_file, "/app/mounted_tools/mounted_tool_0.py"),),
    )
    assert runner.run("concat_text", {"left": "a", "right": "b"}) == {"text": "ok"}

    command = calls[0]["command"]
    assert "-e" in command
    env_idx = command.index("-e")
    assert command[env_idx + 1].startswith("TOOL_RUNNER_REGISTRY_JSON=")
    registry_json = command[env_idx + 1].removeprefix("TOOL_RUNNER_REGISTRY_JSON=")
    assert json.loads(registry_json) == {"concat_text": "mounted_tool_0:concat_text"}
    assert f"{host_file}:/app/mounted_tools/mounted_tool_0.py:ro" in command
    assert "--rm" in command
    assert "--read-only" in command
    assert "65532:65532" in command


def test_resolve_docker_transport_remaps_host_modules() -> None:
    remapped, mounts = resolve_docker_transport(
        {"concat_text": "dsl.tests.tool_impls:concat_text"}
    )
    assert remapped == {"concat_text": "mounted_tool_0:concat_text"}
    assert len(mounts) == 1
    host_path, container_path = mounts[0]
    assert host_path.endswith("tool_impls.py")
    assert container_path == "/app/mounted_tools/mounted_tool_0.py"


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
        docker_import_registry={"concat_text": "dsl.tests.tool_impls:concat_text"},
    )
    assert runner.run("concat_text", {"left": "a", "right": "b"}) == {"ok": True}
    assert calls[0][-1] == "example/tool-runner:latest"
    assert any(
        item.startswith("TOOL_RUNNER_REGISTRY_JSON=") for item in calls[0]
    )
    assert any(":ro" in item and "mounted_tool_0.py" in item for item in calls[0])


def test_policy_dispatch_runner_docker_requires_import_registry() -> None:
    runner = PolicyDispatchRunner(
        tools={"concat_text": lambda **_: {"text": "x"}},
        policies={
            "concat_text": ToolExecutionConfig(
                mode="docker",
                image="example/tool-runner:latest",
            )
        },
    )
    with pytest.raises(RuntimeError, match="docker import path not configured"):
        runner.run("concat_text", {})
