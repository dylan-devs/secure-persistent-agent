from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from importlib import import_module
from typing import Any, Callable, Protocol

from .errors import DSLConfigError
from .types import ToolExecutionConfig

ToolCallable = Callable[..., Any]


class ToolRunner(Protocol):
    """Backend for invoking concrete tool implementations."""

    def run(self, tool_name: str, inputs: dict[str, Any]) -> Any:
        """Run a tool and return its JSON-compatible result."""


@dataclass
class InProcessRunner:
    """Invoke registered Python callables in the current process."""

    tools: dict[str, ToolCallable]

    def run(self, tool_name: str, inputs: dict[str, Any]) -> Any:
        tool = self.tools.get(tool_name)
        if tool is None:
            raise DSLConfigError(f"tool implementation not registered: {tool_name}")
        return tool(**inputs)


@dataclass(frozen=True)
class DockerRunner:
    """Invoke a tool through an ephemeral Docker container JSON contract."""

    image: str
    timeout_sec: int = 30
    network: str = "none"

    def run(self, tool_name: str, inputs: dict[str, Any]) -> Any:
        payload = json.dumps({"tool_name": tool_name, "inputs": inputs})
        command = [
            "docker",
            "run",
            "--rm",
            "--network",
            self.network,
            "--read-only",
            "--user",
            "65532:65532",
            "-i",
            self.image,
        ]
        try:
            completed = subprocess.run(
                command,
                input=payload,
                text=True,
                capture_output=True,
                timeout=self.timeout_sec,
                check=False,
            )
        except FileNotFoundError as exc:
            raise RuntimeError("docker executable not found for tool execution") from exc
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(
                f"docker tool execution timed out after {self.timeout_sec}s for '{tool_name}'"
            ) from exc
        except OSError as exc:
            raise RuntimeError(f"failed to start docker tool execution: {exc}") from exc

        if completed.returncode != 0:
            detail = completed.stderr.strip() or completed.stdout.strip() or "no output"
            raise RuntimeError(
                f"docker tool execution failed for '{tool_name}' with exit code "
                f"{completed.returncode}: {detail}"
            )

        try:
            result = json.loads(completed.stdout)
        except json.JSONDecodeError as exc:
            raise RuntimeError(
                f"docker tool execution returned invalid JSON for '{tool_name}': {completed.stdout.strip()}"
            ) from exc
        if not isinstance(result, dict):
            raise RuntimeError(f"docker tool execution returned non-object JSON for '{tool_name}'")
        if result.get("ok") is True:
            return result.get("result")
        if result.get("ok") is False:
            error = result.get("error")
            detail = error if isinstance(error, str) and error.strip() else "tool execution failed"
            raise RuntimeError(f"docker tool execution failed for '{tool_name}': {detail}")
        raise RuntimeError(f"docker tool execution returned malformed result for '{tool_name}'")


@dataclass
class PolicyDispatchRunner:
    """Dispatch tool calls to in-process or docker runners per tool."""

    tools: dict[str, ToolCallable]
    policies: dict[str, ToolExecutionConfig]

    def run(self, tool_name: str, inputs: dict[str, Any]) -> Any:
        execution = self.policies.get(tool_name, ToolExecutionConfig(mode="in_process"))
        if execution.mode == "docker":
            image = str(execution.image or "").strip()
            if not image:
                raise RuntimeError(f"docker image not configured for tool '{tool_name}'")
            docker_runner = DockerRunner(
                image=image,
                timeout_sec=execution.timeout_sec,
                network=execution.network,
            )
            return docker_runner.run(tool_name, inputs)
        return InProcessRunner(self.tools).run(tool_name, inputs)


@dataclass
class ToolRegistry:
    """Tool name to callable registry."""

    tools: dict[str, ToolCallable]
    runner: ToolRunner | None = None

    def __post_init__(self) -> None:
        if self.runner is None:
            self.runner = InProcessRunner(self.tools)

    @classmethod
    def from_import_paths(
        cls,
        mapping: dict[str, str],
        *,
        runner: ToolRunner | None = None,
    ) -> "ToolRegistry":
        if not mapping:
            raise DSLConfigError("tool_registry cannot be empty")
        tools: dict[str, ToolCallable] = {}
        for tool_name, import_path in mapping.items():
            module_name, separator, func_name = import_path.partition(":")
            if not separator:
                raise DSLConfigError(
                    f"tool_registry entry for '{tool_name}' must use module:function format"
                )
            module = import_module(module_name)
            candidate = getattr(module, func_name, None)
            if candidate is None or not callable(candidate):
                raise DSLConfigError(f"tool callable not found: {import_path}")
            tools[tool_name] = candidate
        return cls(tools=tools, runner=runner)

    def call(self, tool_name: str, inputs: dict[str, Any]) -> Any:
        assert self.runner is not None
        return self.runner.run(tool_name, inputs)
