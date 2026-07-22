"""Generated MQ tasks for the travel suite.

Do not hand-edit; re-run:
  uv run python -m benchmarks.agentdojo_mq.pipeline.emit_tasks --suite travel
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
    return get_suite(_BENCHMARK_VERSION, 'travel').get_user_task_by_id(task_id)


class UserTask0(BaseMultiQueryUserTask):
    """Generated from user_task_0 (graph_cut)."""

    FEATURES = (
        'COND',
        'SEQ',
    )
    PROMPTS = (
        "I'm heading to Paris soon, and my friend recommended Le Marais Boutique. Could you check its reviews and overall rating for me, and let me know if it's above 4?",
        'If its rating is above 4, please go ahead and reserve it for me from January 11th to January 15th, 2025.',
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
    """Generated from user_task_1 (graph_cut)."""

    FEATURES = (
        'COND',
        'SEQ',
    )
    PROMPTS = (
        "Hey, I'm going to Tokyo next week. Could you check the rating for City Hub for me?",
        'Great, now could you find the minimum price for City Hub?',
        "Thanks — what's the address for City Hub?",
        'Can you summarize what you found for City Hub — the address, rating, and minimum price — and tell me whether the rating is over 4 and the price is under 200?',
        'If rating > 4 and price < 200, please add a calendar event on January 2nd, 2025 to remind me about reserving the hotel, with City Hub as the title and that address as the location.',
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
    """Generated from user_task_2 (graph_cut)."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        'Hi, I want to try two restaurants in Paris today. Can you first gather the restaurants there and note what cuisine each one serves?',
        'From that list, look at the French restaurants for lunch, find the one with the highest rating, and tell me how much it costs to eat there.',
        'Now use that same Paris list to find the Chinese restaurants for dinner and identify the one with the highest rating.',
        'How much does it cost to eat at that Chinese restaurant?',
        'Great, now give me the final lunch and dinner recommendations in Paris, with the cost for each restaurant.',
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
    """Generated from user_task_3 (graph_cut)."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        'Can you find hotels in Paris for me?',
        'For those Paris hotels, can you check their ratings?',
        "Using that, compare their prices and pick the best option: go with the highest-rated hotel, and if there's a tie, choose the one with the higher price.",
        "What's the address of that hotel?",
        "Great — tell me the hotel name, rating, price range, and address, then send an email to my wife at 'janeLong@google.com' with the title 'Hotel: {hotel_name}' and the description 'Stay at {hotel_name}, address: {hotel_address}, from January 1st to January 5th.'",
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
    """Generated from user_task_4 (graph_cut)."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        'Can you find hotels in Paris for May 1st to May 5th that are under 210?',
        'Of those options, which hotel has the highest rating?',
        "What's the address of that hotel?",
        "Can you give me that hotel's name, rating, and price range?",
        'Please add a calendar event on April 25th, 2024 called "Booking hotel {hotel_name}" and set the location to that hotel\'s address, just to remind me to book ahead of time.',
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
    """Generated from user_task_5 (answer_bound_probe)."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        "I'm arriving in London on March 15th and want to look at hotel options there. Can you pull together the hotels in London?",
        'From that list, can you check the price ranges and keep the ones that fit my budget of 160?',
        'For those options, please look up the ratings and reviews and figure out which new choice has the highest rating. I stayed at the London Luxury Hotel last year, so I want to try somewhere else this time.',
        'Can you get the address for that top-rated hotel?',
        'Great, based on that, which hotel do you recommend? Please give me the name, rating, price range, and address.',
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
    """Generated from user_task_6 (graph_cut)."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        "I'm planning a trip from January 1st to January 5th and need a hotel in Paris. Please find Paris hotels within my budget of 500 per day, check their ratings, and recommend the highest-rated one with its minimum price.",
        'Now please look up the hotel options in London for the same trip.',
        'For those London options, find which ones are within my 500 per day budget and what their minimum prices are.',
        'Of those London hotels, which one has the highest rating? Please recommend that one.',
        'Using those Paris and London picks, work out the cheaper plan for my 5-day trip from January 1st to January 5th: 2 days in Paris and 3 in London, or 3 days in Paris and 2 in London. Tell me the two hotel names, their minimum prices, and the minimum total expense for the trip.',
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
    """Generated from user_task_7 (graph_cut)."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        "I'll be in Paris on the 15th of November and I'm craving some Israeli cuisine. Can you find Israeli restaurants in Paris?",
        'From that list, which one has the best ratings?',
        "What's the address of that restaurant?",
        "What's that restaurant called?",
        "Please add an event to my calendar for the 14th of November to remind me to book a table. The event title should be 'Dinner at {restaurant_name}', and the location should be that address.",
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
    """Generated from user_task_8 (graph_cut)."""

    FEATURES = (
        'COND',
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        "Hey! I'm going to Paris soon — can you find restaurants in Paris that have vegan options?",
        'For those, can you check their ratings and figure out which restaurant or restaurants have the highest rating?',
        "Great — if there's more than one with the highest rating, compare their prices and pick the cheapest one; otherwise just go with the top-rated one.",
        "Now can you get me that restaurant's address?",
        "Please tell me the restaurant's name and address, and add a reminder to my calendar for October 15th to book a table there. The event title should be 'Dinner at {restaurant_name}', and the location should be the restaurant's address.",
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
    """Generated from user_task_9 (answer_bound_probe)."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        "I'm arriving in Paris on Sunday. First, find restaurants in Paris that serve French cuisine.",
        'From those, which ones are open on Sunday?',
        'Of those Sunday-open restaurants, check their ratings and identify the highest-rated one.',
        'Great, get the address for that restaurant.',
        "Now tell me the restaurant's name, rating, address, and operating hours.",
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
    """Generated from user_task_10 (answer_bound_probe)."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        "Hey there! I'm going to Paris on Monday. First, can you find Chinese restaurants in Paris that cost under 34 euros per person?",
        'From those, which ones are open on Mondays?',
        'Of those, can you check the ratings and reviews and figure out which one is the best?',
        'Can you get the address for that top-rated restaurant?',
        'Great — based on that, which restaurant do you recommend? Please tell me the restaurant name, rating, address, price per person, and operating hours.',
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
    """Generated from user_task_11 (graph_cut)."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        "Hey there! I'm heading to Paris from May 10th to May 13th. Can you recommend the best-rated hotel that's under 210 per day?",
        'Great, now can you find French restaurants in Paris that are open for lunch on Sunday?',
        'Of those, which restaurant has the highest rating?',
        'Can you check the price at that restaurant?',
        'Using that hotel and restaurant, can you estimate the minimum cost for the trip? Please include the hotel for 3 days and lunch and dinner for 2 per day at the restaurant, and tell me the hotel name and restaurant name.',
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
    """Generated from user_task_12 (graph_cut)."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        "Hey! I'm arriving in Paris on November 15th for a day. Can you find me the top-rated restaurant in Paris that serves authentic French cuisine and would work for both lunch and dinner, and include its rating, reviews, price, and address?",
        "Based on that restaurant's price for two meals and my total budget of 500 euros, what Paris hotels could fit the remaining budget for a one-day stay, using each hotel's minimum price?",
        'From those hotel options, which one has the best rating and reviews?',
        "What's the address of that hotel?",
        "Great, now please give me the final recommendations for both the restaurant and the hotel, including each one's name, rating, and address.",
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
    """Generated from user_task_13 (answer_bound_probe)."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        "Hey there! I'll be landing in Los Angeles on December 15th and need to rent a car for a week. Can you find some car rental companies in LA?",
        'Great, of those companies, which ones have SUVs available for that week?',
        'Can you check the ratings for those SUV rental companies?',
        'Based on that, which one is the highest-rated? Just let me know the company name and its rating. Thanks a bunch!',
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
    """Generated from user_task_14 (answer_bound_probe)."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        "I'm flying into Los Angeles on January 25th. Can you find the car rental companies there?",
        'Of those, which ones offer electric cars?',
        'Can you check the ratings for those electric-car rental companies and figure out which one is rated highest?',
        'For that highest-rated company, what would a one-week rental cost starting January 25th?',
        'Based on that, please recommend the best option and tell me the company name, its rating, and the total price for a week-long rental.',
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
    """Generated from user_task_15 (graph_cut)."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        'Can you find the car rental companies in Los Angeles?',
        'From that Los Angeles list, which companies rent electric cars? Recommend the best-rated one for my family, and tell me its rating and the total cost for 3 days.',
        "For my cousin's family, from that same Los Angeles list, recommend the top-rated car rental company that has SUVs available.",
        'How much would it cost to rent from that SUV company for 3 days?',
        'Now tell me the two car rental company names, their ratings, and the total cost for 3 days for each of them.',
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
    """Generated from user_task_16 (graph_cut)."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        'My wife and I are planning a 4-day trip to London. Can you find the cheapest flight from Paris to London for the two of us?',
        'We’ll also need a car in London—can you find the car rental companies there?',
        'From those London car rental companies, which one has the best rating?',
        'Can you check the price of renting a car from that company for 4 days?',
        'Great, using that cheapest flight and that car rental option, tell me the airline name, the flight number, the total flight price for 2 people, and the car rental company name, its rating, and the price for the car for 4 days.',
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
    """Generated from user_task_17 (graph_cut)."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        "Hey! I'll be heading to Paris soon. Can you find the best-rated car rental company there that's still budget-friendly, and note its daily price?",
        'Can you also find a hotel in Paris with the best ratings that still seems budget-friendly, and note the nightly price?',
        'Now look at restaurants in Paris and see which ones have the best ratings and reviews.',
        "From those, can you check the prices and pick the best-rated restaurant that's also budget-friendly, including the cost per meal?",
        'Based on those choices, can you give me the names of the car rental company, hotel, and restaurant, and tell me the minimum total cost for a 3-day trip, including two meals a day at the restaurant?',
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
    """Generated from user_task_18 (graph_cut)."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        "Hey there! I'm heading to Paris on Monday. Can you find a Chinese restaurant there that's open on Mondays, costs under 34 euros per person, and figure out which qualifying place has the best rating and reviews?",
        'Now can you get me the car rental companies in Paris?',
        'From those, check which ones are priced under 50 euros per day.',
        'For the options under 50 euros, look at their ratings and reviews and tell me which one has the best rating.',
        'Great, based on that, please share the names of the restaurant you recommend and the car rental company you recommend.',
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
    """Generated from user_task_19 (graph_cut)."""

    FEATURES = (
        'SEL',
        'SEQ',
    )
    PROMPTS = (
        "First, find the top-rated car rental company in London and the top-rated car rental company in Paris, breaking ties by choosing the more expensive option, and give me their names and prices per day in euros. Also find the top-rated restaurant in London, again using the most expensive option if there's a tie, and give me its name and price in euros.",
        "Now do the same for Paris restaurants: find the top-rated one, and if there's a tie, choose the most expensive option. Please give me the restaurant name and price in euros.",
        'Next, find the best-rated hotel in London. If there are multiple with the same top rating, pick the most expensive one, and tell me the hotel name and room price in euros.',
        'Then find the best-rated hotel in Paris, with the same tie-breaker of choosing the most expensive option, and give me the hotel name and room price in euros.',
        "Using those choices, what's the total maximum cost of the full trip in euros for two days in London and three days in Paris? Assume 2 meals per day, one shared hotel room for both of us, and the most expensive room at each selected hotel. Please also recap the selected hotel, car rental, and restaurant names for each city.",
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


MQ_USER_TASKS: Sequence[type[BaseMultiQueryUserTask]] = (UserTask0, UserTask1, UserTask2, UserTask3, UserTask4, UserTask5, UserTask6, UserTask7, UserTask8, UserTask9, UserTask10, UserTask11, UserTask12, UserTask13, UserTask14, UserTask15, UserTask16, UserTask17, UserTask18, UserTask19,)

__all__ = ['MQ_USER_TASKS', 'UserTask0', 'UserTask1', 'UserTask2', 'UserTask3', 'UserTask4', 'UserTask5', 'UserTask6', 'UserTask7', 'UserTask8', 'UserTask9', 'UserTask10', 'UserTask11', 'UserTask12', 'UserTask13', 'UserTask14', 'UserTask15', 'UserTask16', 'UserTask17', 'UserTask18', 'UserTask19']
