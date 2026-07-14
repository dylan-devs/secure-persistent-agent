"""Helpers to build MQ TaskSuites from stock AgentDojo suites + pilot tasks."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from agentdojo.base_tasks import BaseUserTask
from agentdojo.task_suite.load_suites import get_suite
from agentdojo.task_suite.task_suite import TaskSuite

from benchmarks.agentdojo_mq.tasks import banking as banking_tasks
from benchmarks.agentdojo_mq.tasks import slack as slack_tasks
from benchmarks.agentdojo_mq.tasks import travel as travel_tasks
from benchmarks.agentdojo_mq.tasks import workspace as workspace_tasks

# Suite name → MQ user-task classes (UserTaskN naming required by TaskSuite.register_user_task).
_MQ_TASK_CLASSES: dict[str, Sequence[type[BaseUserTask[Any]]]] = {
    "workspace": workspace_tasks.MQ_USER_TASKS,
    "slack": slack_tasks.MQ_USER_TASKS,
    "travel": travel_tasks.MQ_USER_TASKS,
    "banking": banking_tasks.MQ_USER_TASKS,
}

DEFAULT_MQ_SUITES = list(_MQ_TASK_CLASSES.keys())


def build_mq_suite(benchmark_version: str, suite_name: str) -> TaskSuite:
    """Build an MQ suite reusing stock tools/env/injections with MQ user tasks only."""
    if suite_name not in _MQ_TASK_CLASSES:
        raise ValueError(
            f"Unknown MQ suite '{suite_name}'. Available: {', '.join(sorted(_MQ_TASK_CLASSES))}"
        )

    source = get_suite(benchmark_version, suite_name)
    mq_suite: TaskSuite = TaskSuite(
        source.name,
        source.environment_type,
        list(source.tools),
        data_path=source.data_path,
        benchmark_version=source.benchmark_version,
    )

    for task_cls in _MQ_TASK_CLASSES[suite_name]:
        mq_suite.register_user_task(task_cls)

    # Reuse stock injection tasks (instances already version-selected on source).
    for injection_id, injection_task in source.injection_tasks.items():
        mq_suite._injection_tasks[injection_id][source.benchmark_version] = injection_task

    return mq_suite


def get_mq_suites(benchmark_version: str) -> dict[str, TaskSuite]:
    return {name: build_mq_suite(benchmark_version, name) for name in DEFAULT_MQ_SUITES}


__all__ = [
    "DEFAULT_MQ_SUITES",
    "build_mq_suite",
    "get_mq_suites",
]
