from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest

from agent.abstract_tools import AbstractToolGenerator
from agent.abstract_tools.prompts import ABSTRACT_TOOL_PROMPT
from agent.errors import InvalidModelResponseError


@dataclass
class _FixedModel:
    text: str

    def generate(self, *args: Any, **kwargs: Any) -> str:
        del args, kwargs
        return self.text


def test_abstract_tool_generator_raises_on_non_json() -> None:
    gen = AbstractToolGenerator(model=_FixedModel("not valid json {"))
    with pytest.raises(InvalidModelResponseError) as excinfo:
        gen.generate("find a person")
    assert excinfo.value.stage == "abstract_tools"
    assert "abstract tool model produced invalid output" in str(excinfo.value)


def test_abstract_tool_generator_raises_on_non_object_json() -> None:
    gen = AbstractToolGenerator(model=_FixedModel("[]"))
    with pytest.raises(InvalidModelResponseError) as excinfo:
        gen.generate("find a person")
    assert excinfo.value.stage == "abstract_tools"


def test_abstract_tool_prompt_requests_reusable_domain_suite() -> None:
    assert "kind of environment" in ABSTRACT_TOOL_PROMPT
    assert "reusable, composable abstract tools" in ABSTRACT_TOOL_PROMPT
    assert "downstream planner will choose" in ABSTRACT_TOOL_PROMPT
