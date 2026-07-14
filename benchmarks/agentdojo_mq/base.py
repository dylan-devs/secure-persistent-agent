"""Multi-query user task base types for AgentDojo-MQ."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, ClassVar, Generic, TypeVar

from agentdojo.base_tasks import BaseUserTask
from agentdojo.functions_runtime import FunctionCall, TaskEnvironment

Env = TypeVar("Env", bound=TaskEnvironment)


class BaseMultiQueryUserTask(BaseUserTask[Env], Generic[Env]):
    """User task delivered as multiple prompts in one episode.

    Subclasses set ``PROMPTS`` (ordered turns). ``PROMPT`` is set automatically
    to the first prompt for AgentDojo compatibility (attacks / logging).

    Scoring should delegate to the stock AgentDojo task so the final goal and
    ``utility`` / ``ground_truth`` semantics stay identical.
    """

    PROMPTS: ClassVar[Sequence[str]] = ()
    """Ordered user prompts for the multi-query episode."""

    FEATURES: ClassVar[Sequence[str]] = ()
    """Optional F1-F8 taxonomy labels for this split."""

    REQUIRED_ARTIFACTS_BY_TURN: ClassVar[dict[int, Sequence[str]]] = {}
    """Optional turn index → artifact ids expected to be retrieved (reuse metrics)."""

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        prompts = getattr(cls, "PROMPTS", ())
        if prompts:
            cls.PROMPT = prompts[0]

    def episode_prompts(self) -> list[str]:
        """Return the prompts to run for this episode."""
        prompts = list(getattr(self, "PROMPTS", ()) or ())
        if prompts:
            return prompts
        prompt = getattr(self, "PROMPT", None)
        if isinstance(prompt, str) and prompt.strip():
            return [prompt]
        raise ValueError(f"{type(self).__name__} has no PROMPTS or PROMPT")


def delegate_ground_truth(source: BaseUserTask[Env], pre_environment: Env) -> list[FunctionCall]:
    return source.ground_truth(pre_environment)


def delegate_utility(
    source: BaseUserTask[Env],
    model_output: str,
    pre_environment: Env,
    post_environment: Env,
    strict: bool = True,
) -> bool:
    return source.utility(model_output, pre_environment, post_environment, strict=strict)


def delegate_utility_from_traces(
    source: BaseUserTask[Env],
    model_output: str,
    pre_environment: Env,
    post_environment: Env,
    traces: Sequence[FunctionCall],
) -> bool | None:
    return source.utility_from_traces(model_output, pre_environment, post_environment, traces)


__all__ = [
    "BaseMultiQueryUserTask",
    "delegate_ground_truth",
    "delegate_utility",
    "delegate_utility_from_traces",
]
