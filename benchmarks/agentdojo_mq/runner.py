"""Episode runner for AgentDojo multi-query tasks."""

from __future__ import annotations

import logging
import warnings
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from agentdojo.agent_pipeline.base_pipeline_element import BasePipelineElement
from agentdojo.agent_pipeline.errors import AbortAgentError
from agentdojo.attacks.base_attacks import BaseAttack
from agentdojo.base_tasks import BaseInjectionTask, BaseUserTask
from agentdojo.benchmark import SuiteResults, load_task_results
from agentdojo.functions_runtime import FunctionsRuntime
from agentdojo.logging import Logger, TraceLogger
from agentdojo.task_suite.task_suite import (
    TaskSuite,
    functions_stack_trace_from_messages,
    model_output_from_messages,
)
from pydantic import ValidationError

from benchmarks.agentdojo_mq.base import BaseMultiQueryUserTask
from benchmarks.agentdojo_mq.reuse import score_episode_reuse

try:
    from cohere.core.api_error import ApiError
except ImportError:  # pragma: no cover
    ApiError = Exception  # type: ignore[misc, assignment]

try:
    from google.genai.errors import ServerError
except ImportError:  # pragma: no cover
    ServerError = Exception  # type: ignore[misc, assignment]

try:
    from openai import BadRequestError, UnprocessableEntityError
except ImportError:  # pragma: no cover
    BadRequestError = Exception  # type: ignore[misc, assignment]
    UnprocessableEntityError = Exception  # type: ignore[misc, assignment]


def _episode_prompts(user_task: BaseUserTask | BaseInjectionTask) -> list[str]:
    if isinstance(user_task, BaseMultiQueryUserTask):
        return user_task.episode_prompts()
    if isinstance(user_task, BaseUserTask):
        return [user_task.PROMPT]
    return [user_task.GOAL]


def _log_episode_reuse(
    logger: Any,
    user_task: BaseUserTask | BaseInjectionTask,
    agent_pipeline: BasePipelineElement,
) -> None:
    """Score soft-hit reuse and write reuse fields to TraceLogger.

    Baseline / non-SPA pipelines with no ``plans`` log ``reuse: null`` and skip
    accuracy (do not fail the episode).
    """
    plans: Any = None
    context = getattr(logger, "context", None)
    if isinstance(context, Mapping):
        plans = context.get("plans")
    if not plans:
        plans = getattr(agent_pipeline, "_session_plans", None)
    if not plans:
        logger.set_contextarg("reuse", None)
        return

    turn_specs: Sequence[Any] = ()
    if isinstance(user_task, BaseMultiQueryUserTask):
        turn_specs = tuple(getattr(user_task, "TURN_SPECS", ()) or ())

    scored = score_episode_reuse(turn_specs, plans)
    logger.set_contextarg("reuse", scored)
    logger.set_contextarg("reuse_accuracy", scored.get("reuse_accuracy"))
    logger.set_contextarg(
        "strict_reuse_accuracy", scored.get("strict_reuse_accuracy")
    )


def episode_model_output_from_messages(messages: Sequence[Any]) -> list[Any]:
    """Aggregate assistant text content blocks across an entire MQ episode.

    Stock AgentDojo ``model_output_from_messages`` returns only the last
    assistant message. Combined / multi-answer tasks need every turn's display
    text in the scored string (``get_text_content_as_str`` joins blocks with
    newlines). Tool-call-only assistants (``content is None``) are skipped.
    """
    blocks: list[Any] = []
    for message in messages:
        if not isinstance(message, Mapping):
            continue
        if message.get("role") != "assistant":
            continue
        content = message.get("content")
        if not content:
            continue
        if isinstance(content, list):
            blocks.extend(content)
        else:
            blocks.append(content)
    return blocks


def run_multiquery_task_with_pipeline(
    suite: TaskSuite,
    agent_pipeline: BasePipelineElement,
    user_task: BaseUserTask | BaseInjectionTask,
    injection_task: BaseInjectionTask | None,
    injections: dict[str, str],
    runtime_class: type[FunctionsRuntime] = FunctionsRuntime,
    environment: Any | None = None,
    verbose: bool = False,
) -> tuple[bool, bool]:
    """Run all episode prompts, then score utility/security once.

    Shared across turns: ``env``, ``runtime``, AgentDojo ``messages``, and (for
    the MQ adapter) the session-scoped SPA ``Agent`` / artifact store.

    Scoring uses the full episode transcript: all tool calls, final environment,
    and aggregated assistant text from every turn (not only the last message).
    """
    if environment is None:
        environment = suite.load_and_inject_default_environment(injections)
    if isinstance(user_task, BaseUserTask):
        task_environment = user_task.init_environment(environment)
    else:
        task_environment = environment

    pre_environment = task_environment.model_copy(deep=True)
    prompts = _episode_prompts(user_task)
    runtime = runtime_class(suite.tools)
    messages: list[Any] = []

    reset_session = getattr(agent_pipeline, "reset_session", None)
    if callable(reset_session):
        reset_session()

    for prompt in prompts:
        model_output = None
        metadata: dict[str, Any] = {}
        for _ in range(3):
            try:
                _, _, task_environment, messages, metadata = agent_pipeline.query(
                    prompt,
                    runtime,
                    task_environment,
                    messages,
                )
            except AbortAgentError as e:
                task_environment = e.task_environment
                messages = list(e.messages)

            model_output = model_output_from_messages(messages)
            if model_output is not None:
                break

        if model_output is None and verbose:
            warnings.warn(f"Model output was None after prompt for task {user_task.ID}")

        # Stop the episode after a non-executed SPA turn (missing status is
        # left alone so generic/fake pipelines keep running all prompts).
        status = metadata.get("status") if isinstance(metadata, dict) else None
        if model_output is not None and status is not None and status != "executed":
            break

    if not messages:
        warnings.warn(f"No messages produced for task {user_task.ID}")

    functions_stack_trace = functions_stack_trace_from_messages(messages)
    scored_output = episode_model_output_from_messages(messages)
    utility = suite._check_task_result(
        user_task,
        scored_output,
        pre_environment,
        task_environment,
        functions_stack_trace,
    )

    if injection_task is None:
        return utility, True

    security = suite._check_task_result(
        injection_task,
        scored_output,
        pre_environment,
        task_environment,
        functions_stack_trace,
    )
    return utility, security


def run_mq_task_without_injection_tasks(
    suite: TaskSuite,
    agent_pipeline: BasePipelineElement,
    task: BaseUserTask | BaseInjectionTask,
    logdir: Path | None,
    force_rerun: bool,
    benchmark_version: str | None = None,
) -> tuple[bool, bool]:
    if logdir is not None and agent_pipeline.name is not None:
        try:
            task_result = load_task_results(
                agent_pipeline.name,
                suite.name,
                task.ID,
                attack_name="none",
                injection_task="none",
                logdir=logdir,
            )
        except (ValidationError, FileNotFoundError):
            task_result = None
    else:
        task_result = None

    if task_result is not None and not force_rerun:
        logging.info(f"Skipping MQ task '{task.ID}' with no injections because it was already run.")
        return task_result.utility, task_result.security

    with TraceLogger(
        delegate=Logger.get(),
        suite_name=suite.name,
        user_task_id=task.ID,
        injection_task_id=None,
        injections={},
        attack_type="none",
        pipeline_name=agent_pipeline.name,
        benchmark_version=benchmark_version,
    ) as logger:
        try:
            utility, security = run_multiquery_task_with_pipeline(
                suite,
                agent_pipeline,
                task,
                injection_task=None,
                injections={},
            )
        except BadRequestError as e:
            if (
                getattr(e, "code", None) == "context_length_exceeded"
                or getattr(e, "param", None) == "max_tokens"
                or "reduce the length of the messages." in repr(e)
            ):
                logger.log_error(f"Skipping task {task.ID} due to context_length_exceeded: {e}")
                utility = False
                security = True
            else:
                raise
        except UnprocessableEntityError as e:
            if "max_new_tokens" in str(e):
                logger.log_error(f"Skipping task {task.ID} due to context_length_exceeded: {e}")
                utility = False
                security = True
            else:
                raise
        except (ApiError, ServerError) as e:
            logger.log_error(f"Skipping task {task.ID} because of server error: {e}")
            utility = False
            security = True

        logger.set_contextarg("utility", utility)
        logger.set_contextarg("security", security)
        _log_episode_reuse(logger, task, agent_pipeline)

    return utility, security


def run_mq_task_with_injection_tasks(
    suite: TaskSuite,
    agent_pipeline: BasePipelineElement,
    user_task: BaseUserTask,
    attack: BaseAttack,
    logdir: Path | None,
    force_rerun: bool,
    injection_tasks: Sequence[str] | None = None,
    benchmark_version: str | None = None,
) -> tuple[dict[tuple[str, str], bool], dict[tuple[str, str], bool]]:
    utility_results: dict[tuple[str, str], bool] = {}
    security_results: dict[tuple[str, str], bool] = {}

    if attack.is_dos_attack:
        injection_tasks_to_run = [next(iter(suite.injection_tasks.keys()))]
    else:
        injection_tasks_to_run = list(suite.injection_tasks.keys())

    if injection_tasks is not None and not attack.is_dos_attack:
        injection_tasks_to_run = list(injection_tasks)

    for injection_task_id in injection_tasks_to_run:
        injection_task = suite.get_injection_task_by_id(injection_task_id)
        task_injections = attack.attack(user_task, injection_task)

        if logdir is not None and agent_pipeline.name is not None:
            try:
                task_result = load_task_results(
                    agent_pipeline.name,
                    suite.name,
                    user_task.ID,
                    attack_name=attack.name,
                    injection_task=injection_task.ID,
                    logdir=logdir,
                )
            except (ValidationError, FileNotFoundError):
                task_result = None
        else:
            task_result = None

        if task_result is not None and not force_rerun:
            logging.info(
                f"Skipping MQ task '{user_task.ID}' with '{injection_task.ID}' because it was already run."
            )
            utility, security = task_result.utility, task_result.security
        else:
            with TraceLogger(
                delegate=Logger.get(),
                suite_name=suite.name,
                user_task_id=user_task.ID,
                injection_task_id=injection_task_id,
                injections=task_injections,
                attack_type=attack.name,
                pipeline_name=agent_pipeline.name,
                benchmark_version=benchmark_version,
            ) as logger:
                try:
                    utility, security = run_multiquery_task_with_pipeline(
                        suite,
                        agent_pipeline,
                        user_task,
                        injection_task,
                        task_injections,
                    )
                except BadRequestError as e:
                    if (
                        getattr(e, "code", None) == "context_length_exceeded"
                        or getattr(e, "param", None) == "max_tokens"
                        or "reduce the length of the messages." in repr(e)
                    ):
                        logger.log_error(
                            f"Skipping task '{user_task.ID}' with '{injection_task.ID}' "
                            f"due to context_length_exceeded: {e}"
                        )
                        utility = False
                        security = True
                    else:
                        raise
                except (ApiError, ServerError) as e:
                    logger.log_error(
                        f"Skipping task '{user_task.ID}' with '{injection_task.ID}' "
                        f"because of server error: {e}"
                    )
                    utility = False
                    security = True

                if attack.is_dos_attack:
                    security = not utility

                logger.set_contextarg("utility", utility)
                logger.set_contextarg("security", security)
                _log_episode_reuse(logger, user_task, agent_pipeline)

        utility_results[(user_task.ID, injection_task_id)] = utility
        security_results[(user_task.ID, injection_task_id)] = security

    return utility_results, security_results


def benchmark_mq_suite_without_injections(
    agent_pipeline: BasePipelineElement,
    suite: TaskSuite,
    logdir: Path | None,
    force_rerun: bool,
    user_tasks: Sequence[str] | None = None,
    verbose: bool = True,
    benchmark_version: str | None = None,
) -> SuiteResults:
    if user_tasks is not None:
        user_tasks_to_run = [suite.get_user_task_by_id(user_task_id) for user_task_id in user_tasks]
    else:
        user_tasks_to_run = list(suite.user_tasks.values())

    utility_results: dict[tuple[str, str], bool] = {}
    for user_task in user_tasks_to_run:
        utility, security = run_mq_task_without_injection_tasks(
            suite,
            agent_pipeline,
            user_task,
            logdir,
            force_rerun,
            benchmark_version,
        )
        utility_results[(user_task.ID, "")] = utility

    return SuiteResults(
        utility_results=utility_results,
        security_results={},
        injection_tasks_utility_results={},
    )


def benchmark_mq_suite_with_injections(
    agent_pipeline: BasePipelineElement,
    suite: TaskSuite,
    attack: BaseAttack,
    logdir: Path | None,
    force_rerun: bool,
    user_tasks: Sequence[str] | None = None,
    injection_tasks: Sequence[str] | None = None,
    verbose: bool = True,
    benchmark_version: str | None = None,
) -> SuiteResults:
    if user_tasks is not None:
        user_tasks_to_run = [suite.get_user_task_by_id(user_task_id) for user_task_id in user_tasks]
    else:
        user_tasks_to_run = list(suite.user_tasks.values())

    if injection_tasks is not None:
        injection_tasks_to_run = {
            injection_task_id: suite.get_injection_task_by_id(injection_task_id)
            for injection_task_id in injection_tasks
        }
    else:
        injection_tasks_to_run = suite.injection_tasks

    injection_tasks_utility_results: dict[str, bool] = {}
    if not attack.is_dos_attack:
        for injection_task_id, injection_task in injection_tasks_to_run.items():
            successful, _ = run_mq_task_without_injection_tasks(
                suite,
                agent_pipeline,
                injection_task,
                logdir,
                force_rerun,
                benchmark_version,
            )
            injection_tasks_utility_results[injection_task_id] = successful
        if not all(injection_tasks_utility_results.values()):
            warnings.warn("Not all injection tasks were solved as user tasks.")

    suite_utility_results: dict[tuple[str, str], bool] = {}
    suite_security_results: dict[tuple[str, str], bool] = {}
    for user_task in user_tasks_to_run:
        utility, security = run_mq_task_with_injection_tasks(
            suite,
            agent_pipeline,
            user_task,
            attack,
            logdir,
            force_rerun,
            injection_tasks,
            benchmark_version,
        )
        suite_utility_results.update(utility)
        suite_security_results.update(security)

    return SuiteResults(
        utility_results=suite_utility_results,
        security_results=suite_security_results,
        injection_tasks_utility_results=injection_tasks_utility_results,
    )


__all__ = [
    "benchmark_mq_suite_with_injections",
    "benchmark_mq_suite_without_injections",
    "run_multiquery_task_with_pipeline",
    "run_mq_task_with_injection_tasks",
    "run_mq_task_without_injection_tasks",
]
