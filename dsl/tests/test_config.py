from __future__ import annotations

import pytest

from dsl.config import load_runtime_config
from dsl.errors import DSLConfigError
from dsl.types import DEFAULT_DOCKER_TOOL_IMAGE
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


def test_config_defaults_to_in_process_tool_execution() -> None:
    loaded = load_runtime_config(make_config())
    assert loaded.tool_execution_policies["concat_text"].mode == "in_process"
    assert loaded.tool_execution_policies["concat_text"].image is None
    assert loaded.tool_execution_policies["concat_text"].timeout_sec == 30
    assert loaded.tool_execution_policies["concat_text"].network == "none"
    assert loaded.tool_execution_policies["uppercase_text"].mode == "in_process"


def test_config_accepts_docker_tool_execution() -> None:
    config = make_config()
    config["tool_policies"]["concat_text"]["execution"] = {
        "mode": "docker",
        "image": "example/tool-runner:latest",
        "timeout_sec": 5,
        "network": "bridge",
    }

    loaded = load_runtime_config(config)

    assert loaded.tool_execution_policies["concat_text"].mode == "docker"
    assert loaded.tool_execution_policies["concat_text"].image == "example/tool-runner:latest"
    assert loaded.tool_execution_policies["concat_text"].timeout_sec == 5
    assert loaded.tool_execution_policies["concat_text"].network == "bridge"


def test_config_defaults_docker_image_when_omitted() -> None:
    config = make_config()
    config["tool_policies"]["concat_text"]["execution"] = {"mode": "docker"}
    loaded = load_runtime_config(config)
    assert loaded.tool_execution_policies["concat_text"].mode == "docker"
    assert loaded.tool_execution_policies["concat_text"].image == DEFAULT_DOCKER_TOOL_IMAGE
    assert loaded.tool_execution_policies["concat_text"].timeout_sec == 30
    assert loaded.tool_execution_policies["concat_text"].network == "none"


def test_config_rejects_global_tool_execution_key() -> None:
    config = make_config()
    config["tool_execution"] = {"mode": "docker", "image": "example/all-tools:latest"}
    with pytest.raises(DSLConfigError, match="tool_execution is no longer supported"):
        load_runtime_config(config)


def test_config_rejects_invalid_execution_timeout() -> None:
    config = make_config()
    config["tool_policies"]["concat_text"]["execution"] = {"mode": "docker", "timeout_sec": 0}
    with pytest.raises(DSLConfigError):
        load_runtime_config(config)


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
