from __future__ import annotations

import pytest

from dsl.config import load_runtime_config
from dsl.errors import DSLConfigError
from dsl.tests.helpers import make_config, make_non_linear_confidentiality_lattice


def test_config_rejects_unknown_policy_label() -> None:
    config = make_config()
    config["tool_policies"]["concat_text"]["input"]["confidentiality"] = "topsecret"
    with pytest.raises(DSLConfigError):
        load_runtime_config(config)


def test_config_accepts_non_linear_lattice() -> None:
    config = make_config(lattice=make_non_linear_confidentiality_lattice())
    config["tool_policies"]["concat_text"]["input"]["confidentiality"] = "internal"
    loaded = load_runtime_config(config)
    assert "hr" in loaded.confidentiality_order
    assert "finance" in loaded.confidentiality_order


def test_config_accepts_explicit_schema_registries() -> None:
    config = make_config()
    config["concrete_tool_input_schemas"] = {
        "concat_text": {
            "type": "object",
            "properties": {"left": {"type": "string"}, "right": {"type": "string"}},
            "required": ["left", "right"],
            "additionalProperties": False,
        }
    }
    config["concrete_tool_output_schemas"] = {
        "concat_text": {
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
            "additionalProperties": False,
        }
    }
    config["abstract_tool_input_schemas"] = {
        "lookup_profile": {
            "type": "object",
            "properties": {"person_name": {"type": "string"}},
            "required": ["person_name"],
            "additionalProperties": False,
        }
    }
    config["abstract_tool_output_schemas"] = {
        "lookup_profile": {
            "type": "object",
            "properties": {"full_name": {"type": "string"}},
            "required": ["full_name"],
            "additionalProperties": False,
        }
    }

    loaded = load_runtime_config(config)
    assert loaded.concrete_tool_input_schemas["concat_text"]["required"] == ["left", "right"]
    assert loaded.concrete_tool_output_schemas["concat_text"]["required"] == ["text"]
    assert loaded.abstract_tool_input_schemas["lookup_profile"]["required"] == ["person_name"]
    assert loaded.abstract_tool_output_schemas["lookup_profile"]["required"] == ["full_name"]


def test_config_requires_display_policy() -> None:
    config = make_config()
    config.pop("display_policy")
    with pytest.raises(DSLConfigError):
        load_runtime_config(config)


def test_config_rejects_unknown_display_policy_label() -> None:
    config = make_config()
    config["display_policy"]["confidentiality"] = "topsecret"
    with pytest.raises(DSLConfigError):
        load_runtime_config(config)
