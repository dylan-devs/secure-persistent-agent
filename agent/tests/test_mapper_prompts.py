from __future__ import annotations

from agent.abstract_concrete_mapping.prompts import tool_mapper_prompt
from agent.abstract_tools.prompts import abstract_tool_prompt


def test_tool_mapper_prompt_includes_few_shot_examples() -> None:
    abstract = {"name": "x", "description": "d", "input_schema": {}, "output_schema": {}}
    text = tool_mapper_prompt(abstract)
    assert "### Example 1" in text
    assert "**Abstract tool:**" in text
    assert "**Concrete tool:**" in text
    assert "**Response:**" in text
    assert "lookup_contact" in text
    assert "search_profile_api" in text
    assert "display_name" in text
    assert "delete_file" in text
    assert "list_recent_events" in text
    assert "fetch_latest_events" in text
    assert "start_date" in text
    assert "## Given" in text
    assert "## Task" in text
    assert "## Compatibility" in text
    assert "### Data flow and validation" in text
    assert "### Mapping function shapes" in text
    assert "Runtime validation order" not in text
    assert "Drop unsupported abstract inputs" in text
    assert "Partial outputs are OK" in text
    assert "not** in `required`" in text
    assert "runtime validates" in text
    assert "Fail mainly when" in text


def test_tool_mapper_prompt_optional_mapper_context() -> None:
    abstract = {"name": "x", "description": "d", "input_schema": {}, "output_schema": {}}
    payload = "Tools run in EU region only."
    assert payload not in tool_mapper_prompt(abstract)
    text = tool_mapper_prompt(abstract, mapper_context=payload)
    assert payload in text


def test_abstract_tool_prompt_includes_schema_guidance() -> None:
    text = abstract_tool_prompt()
    assert "## Given" in text
    assert "User query" in text
    assert "## Task" in text
    assert "Schema guidance" in text
    assert "optional" in text.lower()
    assert "filtering" in text.lower()
    assert "optional_filter" in text
    assert "## Examples" in text
    assert "### Example 1" in text
    assert "search_documents" in text
    assert '"tools": []' in text
    assert "list_bins" in text
    assert "reserve_bin" in text
