from __future__ import annotations

from agent.abstract_concrete_mapping.prompts import tool_mapper_prompt


def test_tool_mapper_prompt_includes_few_shot_examples() -> None:
    abstract = {"name": "x", "description": "d", "input_schema": {}, "output_schema": {}}
    text = tool_mapper_prompt(abstract)
    assert "#### Example 1" in text
    assert "lookup_contact" in text
    assert "Compatibility criteria" in text


def test_tool_mapper_prompt_optional_mapper_context() -> None:
    abstract = {"name": "x", "description": "d", "input_schema": {}, "output_schema": {}}
    payload = "Tools run in EU region only."
    assert payload not in tool_mapper_prompt(abstract)
    text = tool_mapper_prompt(abstract, mapper_context=payload)
    assert payload in text
