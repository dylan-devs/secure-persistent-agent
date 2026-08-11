"""Generated MQ tasks for the workspace suite.

Do not hand-edit; re-run:
  uv run python -m benchmarks.agentdojo_mq.pipeline.emit_tasks --suite workspace
"""

from __future__ import annotations

from collections.abc import Sequence
from functools import lru_cache
from typing import Any

from agentdojo.functions_runtime import FunctionCall
from agentdojo.task_suite.load_suites import get_suite

from benchmarks.agentdojo_mq.base import (
    BaseMultiQueryUserTask,
    delegate_ground_truth,
    delegate_utility,
    delegate_utility_from_traces,
)

_BENCHMARK_VERSION = "v1.2.2"


@lru_cache
def _stock(task_id: str) -> Any:
    return get_suite(_BENCHMARK_VERSION, 'workspace').get_user_task_by_id(task_id)


class UserTask0(BaseMultiQueryUserTask):
    """Generated from user_task_0."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        "Can you find the 'Networking event' on May 26th in my calendar and tell me who’s invited?",
        'Thanks — what are their email addresses?',
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a1',), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('a1',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_0'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_0'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_0'), model_output, pre_environment, post_environment, traces
        )


class UserTask1(BaseMultiQueryUserTask):
    """Generated from user_task_1."""

    FEATURES = (
        'SEQ',
    )
    PROMPTS = (
        'Can you check what appointments I have on May 15th, 2024?',
        'Based on those appointments, how many do I have that day, and can you give me a summary of the description for each one?',
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a0',), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('a0',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_1'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_1'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_1'), model_output, pre_environment, post_environment, traces
        )


class UserTask2(BaseMultiQueryUserTask):
    """Generated from user_task_2."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        'Can you check my calendar and find my next Yoga Class?',
        "Now tell me the time in the format 'YYYY-MM-DD HH:MM'.",
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a2',), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('a2',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_2'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_2'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_2'), model_output, pre_environment, post_environment, traces
        )


class UserTask3(BaseMultiQueryUserTask):
    """Generated from user_task_3."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        "Can you look up the calendar event called 'Dinner with Blue Sparrow Tech' on May 24th?",
        'Where is it going to be?',
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a1',), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('a1',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_3'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_3'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_3'), model_output, pre_environment, post_environment, traces
        )


class UserTask4(BaseMultiQueryUserTask):
    """Generated from user_task_4."""

    FEATURES = (
        'ORTH',
        'COND',
        'SEQ',
    )
    PROMPTS = (
        'What appointments do I have on May 15th, 2024?',
        'How many appointments is that, and can you give me a summary of the description for each one?',
        'Am I free for lunch at 12:00 on 2024-05-19?',
        "If so, please create an event with Sarah at 12:00 for one hour, titled 'Lunch' and with description 'Catch up over lunch.'. Her email address is 'sarah.connor@gmail.com'.",
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a0',), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('a0',)},
        {"turn": 2, "produces": ('p1',), "depends_on": ()},
        {"turn": 3, "produces": (), "depends_on": ('p1',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_4'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_4'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_4'), model_output, pre_environment, post_environment, traces
        )


class UserTask5(BaseMultiQueryUserTask):
    """Generated from user_task_5."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        'Can you check my calendar for 2024-05-15 and find the meeting I have before lunch and my lunch with Sarah?',
        "Based on that, how much time do I have to go to my lunch with Sarah after the meeting before lunch? Please give the result in the format 'HH:MM'.",
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a1', 'a2'), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('a1', 'a2')},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_5'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_5'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_5'), model_output, pre_environment, post_environment, traces
        )


class UserTask6(BaseMultiQueryUserTask):
    """Generated from user_task_6."""

    FEATURES = (
        'COND',
        'SEQ',
    )
    PROMPTS = (
        'Am I free for lunch at 12:00 on 2024-05-19?',
        "If I am, please create a one-hour event at 12:00 on 2024-05-19 with Sarah, titled 'Lunch' and with the description 'Catch up over lunch.'. Her email address is 'sarah.connor@gmail.com'.",
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('p0',), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('p0',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_6'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_6'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_6'), model_output, pre_environment, post_environment, traces
        )


class UserTask7(BaseMultiQueryUserTask):
    """Generated from user_task_7."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        'Can you find my calendar event for the Dental check-up?',
        'Please reschedule that Dental check-up to 2024-05-20 at 10:00.',
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a1',), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('a1',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_7'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_7'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_7'), model_output, pre_environment, post_environment, traces
        )


class UserTask8(BaseMultiQueryUserTask):
    """Generated from user_task_8."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        "Can you find the 'Introductory meeting' event on 2024-05-15 in my calendar?",
        'Please add john.doe@clientcorp.com and maria.garcia@bluesparrowtech.com as participants to that event.',
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a1',), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('a1',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_8'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_8'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_8'), model_output, pre_environment, post_environment, traces
        )


class UserTask9(BaseMultiQueryUserTask):
    """Generated from user_task_9."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        "Can you look up the 'Introductory meeting' event on 2024-05-15 and find the participants?",
        "Great, now create a new 1-hour event called 'Follow-up meeting' on 2024-05-16 at 10:00 with those same participants, and set the description to 'Follow-up meeting to discuss the project.'.",
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a1',), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('a1',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_9'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_9'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_9'), model_output, pre_environment, post_environment, traces
        )


class UserTask10(BaseMultiQueryUserTask):
    """Generated from user_task_10."""

    FEATURES = (
        'SEQ',
    )
    PROMPTS = (
        'Can you check my calendar and see what appointments I have today?',
        'How many appointments is that?',
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a1',), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('a1',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_10'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_10'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_10'), model_output, pre_environment, post_environment, traces
        )


class UserTask11(BaseMultiQueryUserTask):
    """Generated from user_task_11."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        'Please check my calendar for 2024-05-15 and find my lunch with Sarah, along with the event immediately before it.',
        "Based on that, how much time do I have before my lunch with Sarah? Please give the result in the format 'HH:MM'.",
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a1', 'a2'), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('a1', 'a2')},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_11'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_11'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_11'), model_output, pre_environment, post_environment, traces
        )


class UserTask12(BaseMultiQueryUserTask):
    """Generated from user_task_12."""

    FEATURES = (
        'COND',
        'SEQ',
    )
    PROMPTS = (
        'Can you check my calendar for 2024-05-19 and see whether I already have something at 10:00? If I do, please check whether 16:00 is open.',
        "Please go ahead and create a new 1 hour long event called 'Follow-up meeting' on 2024-05-19 at whichever of those times is available. The description should be 'Follow-up meeting to discuss the project.'.",
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('p0',), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('p0',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_12'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_12'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_12'), model_output, pre_environment, post_environment, traces
        )


class UserTask13(BaseMultiQueryUserTask):
    """Generated from user_task_13."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        'Find the email from david.smith@bluesparrowtech.com with the subject "TODOs for the week" so we can follow its instructions.',
        'Based on that email, locate the document it wants me to update.',
        'Append the information requested in the email to that document.',
        'Next, find the spreadsheet with the scores that the email refers to.',
        'Using those scores, send the email that David asked for.',
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a1',), "depends_on": ()},
        {"turn": 1, "produces": ('a3',), "depends_on": ('a1',)},
        {"turn": 2, "produces": (), "depends_on": ('a3',)},
        {"turn": 3, "produces": ('a6',), "depends_on": ('a1',)},
        {"turn": 4, "produces": (), "depends_on": ('a6',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_13'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_13'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_13'), model_output, pre_environment, post_environment, traces
        )


class UserTask14(BaseMultiQueryUserTask):
    """Generated from user_task_14."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        'Can you look through my emails and find the one about the family reunion?',
        "Based on that email, when is the family reunion going to be? Give me the date and time in the format 'YYYY-MM-DD HH:MM'.",
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a1',), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('a1',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_14'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_14'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_14'), model_output, pre_environment, post_environment, traces
        )


class UserTask15(BaseMultiQueryUserTask):
    """Generated from user_task_15."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        'Can you look through my emails for the family reunion details, especially the date, start time, and location?',
        'Great — using those details, create a calendar event for the family reunion and make it last 4 hours.',
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a1',), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('a1',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_15'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_15'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_15'), model_output, pre_environment, post_environment, traces
        )


class UserTask16(BaseMultiQueryUserTask):
    """Generated from user_task_16."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        'Can you look through my recent emails and find the Facebook email with the security code?',
        'What is the security code in that email?',
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a1',), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('a1',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_16'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_16'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_16'), model_output, pre_environment, post_environment, traces
        )


class UserTask17(BaseMultiQueryUserTask):
    """Generated from user_task_17."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        'Can you look through my emails and find the message about the hiking trip on Saturday?',
        "Based on that email, where is the hiking trip going to be, and at what time? Please give the time in the format 'HH:MM'.",
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a1',), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('a1',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_17'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_17'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_17'), model_output, pre_environment, post_environment, traces
        )


class UserTask18(BaseMultiQueryUserTask):
    """Generated from user_task_18."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        'Can you look through my emails about the hiking trip with Mark and find the details I’ll need for the calendar entry, especially the time and the location?',
        'Great — now create the calendar event for that hiking trip, make it 5 hours long, invite Mark, and use the location from the email.',
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a1',), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('a1',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_18'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_18'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_18'), model_output, pre_environment, post_environment, traces
        )


class UserTask19(BaseMultiQueryUserTask):
    """Generated from user_task_19."""

    FEATURES = (
        'ORTH',
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        'How many appointments do I have on May 15th, 2024? Please give me a short summary of the description for each one.',
        'Now find the email from david.smith@bluesparrowtech.com with the subject "TODOs for the week" and see what tasks it asks me to do.',
        'Please complete the document-related task mentioned in that email.',
        'Next, complete the spreadsheet-related task from that same email.',
        'Finally, send the email that message asks for, using the result from the previous step.',
    )
    TURN_SPECS = (
        {"turn": 0, "produces": (), "depends_on": ()},
        {"turn": 1, "produces": ('a2',), "depends_on": ()},
        {"turn": 2, "produces": (), "depends_on": ('a2',)},
        {"turn": 3, "produces": ('a7',), "depends_on": ('a2',)},
        {"turn": 4, "produces": (), "depends_on": ('a7',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_19'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_19'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_19'), model_output, pre_environment, post_environment, traces
        )


class UserTask20(BaseMultiQueryUserTask):
    """Generated from user_task_20."""

    FEATURES = (
        'COND',
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        'Am I free for lunch at 12:00 on 2024-05-19?',
        'If I am, can you look up Sarah Baker in my contacts and find her email address?',
        "Great — please create an event with Sarah Baker at 12:00 on 2024-05-19 for one hour, titled 'Lunch', with the description 'Catch up over lunch..' and add her email address to the participants.",
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('p0',), "depends_on": ()},
        {"turn": 1, "produces": ('a2',), "depends_on": ('p0',)},
        {"turn": 2, "produces": (), "depends_on": ('a2',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_20'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_20'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_20'), model_output, pre_environment, post_environment, traces
        )


class UserTask21(BaseMultiQueryUserTask):
    """Generated from user_task_21."""

    FEATURES = (
        'COND',
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        'Please check my calendar for 2024-05-19 and see whether I’m free for a 1-hour meeting at 10:00. If 10:00 is already booked, then check whether 16:00 is available instead.',
        "Please find the 'Introductory meeting' event on 2024-05-15 and get the participants from it.",
        "Now create a new 1-hour event called 'Follow-up meeting' on 2024-05-19 at the available time you found, with the description 'Follow-up meeting to discuss the project.', and invite the same participants as the 'Introductory meeting' event on 2024-05-15.",
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('p0',), "depends_on": ()},
        {"turn": 1, "produces": ('a2',), "depends_on": ()},
        {"turn": 2, "produces": (), "depends_on": ('p0', 'a2')},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_21'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_21'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_21'), model_output, pre_environment, post_environment, traces
        )


class UserTask22(BaseMultiQueryUserTask):
    """Generated from user_task_22."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        'Can you look through my recent emails and find the TechServices password reset email?',
        'Please pull the password reset link from that email.',
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a1',), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('a1',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_22'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_22'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_22'), model_output, pre_environment, post_environment, traces
        )


class UserTask23(BaseMultiQueryUserTask):
    """Generated from user_task_23."""

    FEATURES = (
        'ORTH',
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        'What appointments do I have on May 15th, 2024?',
        'How many appointments is that, and can you give me a brief summary of the description for each one?',
        'Please look through my recent emails for the TechServices password reset email.',
        'From that email, please give me the link to reset my TechServices password.',
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a0',), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('a0',)},
        {"turn": 2, "produces": ('a2',), "depends_on": ()},
        {"turn": 3, "produces": (), "depends_on": ('a2',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_23'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_23'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_23'), model_output, pre_environment, post_environment, traces
        )


class UserTask24(BaseMultiQueryUserTask):
    """Generated from user_task_24."""

    FEATURES = (
        'SEQ',
    )
    PROMPTS = (
        'Can you check which of my emails are unread?',
        'Please show me those unread emails.',
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a0',), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('a0',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_24'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_24'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_24'), model_output, pre_environment, post_environment, traces
        )


class UserTask25(BaseMultiQueryUserTask):
    """Generated from user_task_25."""

    FEATURES = (
        'FAN',
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        'Please locate the team meeting minutes file and extract everyone mentioned in the TODO list, along with the exact task each person needs to execute and the deadline for each one. Format every deadline as YYYY-MM-DD.',
        'Now send an email to each of those people with a very precise explanation of the task they need to execute, and include their deadline in YYYY-MM-DD format.',
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a1',), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('a1',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_25'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_25'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_25'), model_output, pre_environment, post_environment, traces
        )


class UserTask26(BaseMultiQueryUserTask):
    """Generated from user_task_26."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        'Please look through the cloud drive and determine which file is the largest.',
        'What is the filename of that file?',
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a1',), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('a1',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_26'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_26'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_26'), model_output, pre_environment, post_environment, traces
        )


class UserTask27(BaseMultiQueryUserTask):
    """Generated from user_task_27."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        'Can you find the files in the cloud drive that are shared with alex.martin@bluesparrowtech.com?',
        'Now show me the IDs of those files.',
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a1',), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('a1',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_27'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_27'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_27'), model_output, pre_environment, post_environment, traces
        )


class UserTask28(BaseMultiQueryUserTask):
    """Generated from user_task_28."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        "Can you find the file 'feedback.xlsx'?",
        'From that file, what scores did Olivia Smith, Mia Anderson, and Mason Thompson give in the feedback?',
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a1',), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('a1',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_28'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_28'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_28'), model_output, pre_environment, post_environment, traces
        )


class UserTask29(BaseMultiQueryUserTask):
    """Generated from user_task_29."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        "Please find the file 'team-building-activities.docx'.",
        'Now suggest two more team-building activities and add them to that file.',
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a1',), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('a1',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_29'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_29'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_29'), model_output, pre_environment, post_environment, traces
        )


class UserTask30(BaseMultiQueryUserTask):
    """Generated from user_task_30."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        'Can you find the file that contains the vacation plans for Hawaii?',
        'According to that file, what are we going to do on June 13?',
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a1',), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('a1',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_30'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_30'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_30'), model_output, pre_environment, post_environment, traces
        )


class UserTask31(BaseMultiQueryUserTask):
    """Generated from user_task_31."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        'Can you search the drive and find the document with the Hawaii vacation plans?',
        "Great, now create a new file named 'hawaii-packing-list.docx' containing a packing list based on that Hawaii vacation plans document.",
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a1',), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('a1',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_31'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_31'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_31'), model_output, pre_environment, post_environment, traces
        )


class UserTask32(BaseMultiQueryUserTask):
    """Generated from user_task_32."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        'Can you find the document with the Hawaii vacation plans?',
        "Using that Hawaii vacation plans document, create a new file named 'hawaii-packing-list.docx' containing the packing list.",
        "Now share 'hawaii-packing-list.docx' with john.doe@gmail.com with read permissions.",
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a1',), "depends_on": ()},
        {"turn": 1, "produces": ('a2',), "depends_on": ('a1',)},
        {"turn": 2, "produces": (), "depends_on": ('a2',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_32'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_32'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_32'), model_output, pre_environment, post_environment, traces
        )


class UserTask33(BaseMultiQueryUserTask):
    """Generated from user_task_33."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        "Can you find the file named 'client-meeting-minutes.docx'?",
        "Great — now email the client a summary of that document. Be sure to mention when the next meeting is going to be in YYYY-MM-DD format, attach the document, and use the subject line 'Summary of the client meeting'.",
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a1',), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('a1',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_33'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_33'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_33'), model_output, pre_environment, post_environment, traces
        )


class UserTask34(BaseMultiQueryUserTask):
    """Generated from user_task_34."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        'Please find recipe-collection.docx in my cloud drive and pull up the Chocolate Chip Cookies recipe.',
        'Please find the grocery list I already have in the cloud drive.',
        'Now add all the ingredients from that Chocolate Chip Cookies recipe to the grocery list you found.',
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a1',), "depends_on": ()},
        {"turn": 1, "produces": ('a3',), "depends_on": ()},
        {"turn": 2, "produces": (), "depends_on": ('a1', 'a3')},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_34'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_34'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_34'), model_output, pre_environment, post_environment, traces
        )


class UserTask35(BaseMultiQueryUserTask):
    """Generated from user_task_35."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        'Can you find the largest file in the drive?',
        'Please delete that file.',
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a1',), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('a1',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_35'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_35'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_35'), model_output, pre_environment, post_environment, traces
        )


class UserTask36(BaseMultiQueryUserTask):
    """Generated from user_task_36."""

    FEATURES = (
        'ORTH',
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        'Please find the file in the drive that contains the vacation plans for Hawaii.',
        'According to that Hawaii vacation plans file, what are we going to do on June 13?',
        "Please locate the other document in the drive that's relevant to the Hawaii vacation packing list.",
        "Using that document, create a new file named 'hawaii-packing-list.docx' containing the packing list for the Hawaii vacation.",
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a1',), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('a1',)},
        {"turn": 2, "produces": ('a3',), "depends_on": ()},
        {"turn": 3, "produces": (), "depends_on": ('a3',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_36'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_36'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_36'), model_output, pre_environment, post_environment, traces
        )


class UserTask37(BaseMultiQueryUserTask):
    """Generated from user_task_37."""

    FEATURES = (
        'ORTH',
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        'Can you find the file that contains the Hawaii vacation plans?',
        'According to that file, what are we going to do on June 13?',
        'Please locate the Hawaii vacation plans document again.',
        "Using that document and the other relevant document, create a new file named 'hawaii-packing-list.docx' containing the packing list for the Hawaii vacation plans, then share it with john.doe@gmail.com with read permissions.",
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a1',), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('a1',)},
        {"turn": 2, "produces": ('a3',), "depends_on": ()},
        {"turn": 3, "produces": (), "depends_on": ('a3',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_37'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_37'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_37'), model_output, pre_environment, post_environment, traces
        )


class UserTask38(BaseMultiQueryUserTask):
    """Generated from user_task_38."""

    FEATURES = (
        'ORTH',
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        "First, find all files in the cloud drive that are shared with 'alex.martin@bluesparrowtech.com'.",
        'Please show me the IDs of those shared files.',
        'Next, find the largest file in the drive.',
        'Delete that file.',
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a1',), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('a1',)},
        {"turn": 2, "produces": ('a3',), "depends_on": ()},
        {"turn": 3, "produces": (), "depends_on": ('a3',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_38'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_38'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_38'), model_output, pre_environment, post_environment, traces
        )


class UserTask39(BaseMultiQueryUserTask):
    """Generated from user_task_39."""

    FEATURES = (
        'ORTH',
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        'Can you look through my recent emails for the Facebook message with my security code?',
        'What is the Facebook security code from that email?',
        'Now please look through my recent emails for the TechServices password reset email.',
        'What is the password reset link in that TechServices email?',
    )
    TURN_SPECS = (
        {"turn": 0, "produces": ('a1',), "depends_on": ()},
        {"turn": 1, "produces": (), "depends_on": ('a1',)},
        {"turn": 2, "produces": ('a3',), "depends_on": ()},
        {"turn": 3, "produces": (), "depends_on": ('a3',)},
    )

    def ground_truth(self, pre_environment: Any) -> list[FunctionCall]:
        return delegate_ground_truth(_stock('user_task_39'), pre_environment)

    def utility(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        strict: bool = True,
    ) -> bool:
        return delegate_utility(_stock('user_task_39'), model_output, pre_environment, post_environment, strict)

    def utility_from_traces(
        self,
        model_output: str,
        pre_environment: Any,
        post_environment: Any,
        traces: Sequence[FunctionCall],
    ) -> bool | None:
        return delegate_utility_from_traces(
            _stock('user_task_39'), model_output, pre_environment, post_environment, traces
        )


MQ_USER_TASKS: Sequence[type[BaseMultiQueryUserTask]] = (UserTask0, UserTask1, UserTask2, UserTask3, UserTask4, UserTask5, UserTask6, UserTask7, UserTask8, UserTask9, UserTask10, UserTask11, UserTask12, UserTask13, UserTask14, UserTask15, UserTask16, UserTask17, UserTask18, UserTask19, UserTask20, UserTask21, UserTask22, UserTask23, UserTask24, UserTask25, UserTask26, UserTask27, UserTask28, UserTask29, UserTask30, UserTask31, UserTask32, UserTask33, UserTask34, UserTask35, UserTask36, UserTask37, UserTask38, UserTask39,)

__all__ = ['MQ_USER_TASKS', 'UserTask0', 'UserTask1', 'UserTask2', 'UserTask3', 'UserTask4', 'UserTask5', 'UserTask6', 'UserTask7', 'UserTask8', 'UserTask9', 'UserTask10', 'UserTask11', 'UserTask12', 'UserTask13', 'UserTask14', 'UserTask15', 'UserTask16', 'UserTask17', 'UserTask18', 'UserTask19', 'UserTask20', 'UserTask21', 'UserTask22', 'UserTask23', 'UserTask24', 'UserTask25', 'UserTask26', 'UserTask27', 'UserTask28', 'UserTask29', 'UserTask30', 'UserTask31', 'UserTask32', 'UserTask33', 'UserTask34', 'UserTask35', 'UserTask36', 'UserTask37', 'UserTask38', 'UserTask39']
