from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent import Agent
from agent.abstract_concrete_mapping import ConcreteToolSet
from agent.models import LocalModel
from agent import utils as agent_utils

from .tool_impls import concat_text, uppercase_text


def _load_concrete_tools() -> ConcreteToolSet:
    fixture = Path(__file__).parent / "fixtures" / "concrete_tools.json"
    return ConcreteToolSet.from_dict(json.loads(fixture.read_text(encoding="utf-8")))


def test_agent_requires_concrete_tool_implementations_for_all_tools() -> None:
    concrete_tools = _load_concrete_tools()

    with pytest.raises(ValueError, match="missing tool implementations"):
        Agent(
            model=LocalModel(name="local"),
            concrete_tools=concrete_tools,
            tool_implementations={"concat_text": concat_text},
            use_default_ifc_config=False,
        )


def test_agent_rejects_non_concrete_mode() -> None:
    concrete_tools = _load_concrete_tools()
    with pytest.raises(ValueError, match="only concrete_only mode"):
        Agent(
            model=LocalModel(name="local"),
            concrete_tools=concrete_tools,
            tool_implementations={
                "concat_text": concat_text,
                "uppercase_text": uppercase_text,
            },
            mode="abstract_only",
            use_default_ifc_config=False,
        )


def test_agent_invalid_model_output_raises_value_error() -> None:
    concrete_tools = _load_concrete_tools()
    model = LocalModel(name="local")
    agent = Agent(
        model=model,
        concrete_tools=concrete_tools,
        tool_implementations={
            "concat_text": concat_text,
            "uppercase_text": uppercase_text,
        },
        use_default_ifc_config=False,
    )

    with pytest.raises(ValueError, match="model response is not valid JSON"):
        agent.plan("turn hello world into uppercase")


def test_agent_accepts_ifc_config_file_path(tmp_path: Path) -> None:
    concrete_tools = _load_concrete_tools()
    ifc_cfg = {
        "lattice": {
            "confidentiality": {"labels": ["public"], "flows_to": []},
            "integrity": {"labels": ["trusted"], "flows_to": []},
        },
        "tool_policies": {
            "concat_text": {
                "input": {"confidentiality": "public", "integrity": "trusted"},
                "output": {"confidentiality": "public", "integrity": "trusted"},
            },
            "uppercase_text": {
                "input": {"confidentiality": "public", "integrity": "trusted"},
                "output": {"confidentiality": "public", "integrity": "trusted"},
            },
        },
        "query_label": {"confidentiality": "public", "integrity": "trusted"},
    }
    cfg_path = tmp_path / "agent_ifc_config.json"
    cfg_path.write_text(json.dumps(ifc_cfg), encoding="utf-8")

    agent = Agent(
        model=LocalModel(name="local"),
        concrete_tools=concrete_tools,
        tool_implementations={
            "concat_text": concat_text,
            "uppercase_text": uppercase_text,
        },
        ifc_config_path=str(cfg_path),
    )

    assert agent._executor.ifc_lattice == ifc_cfg["lattice"]
    assert agent._executor.ifc_tool_policies == ifc_cfg["tool_policies"]
    assert agent._executor.ifc_query_label == ifc_cfg["query_label"]


def test_agent_rejects_invalid_ifc_config_json(tmp_path: Path) -> None:
    concrete_tools = _load_concrete_tools()
    cfg_path = tmp_path / "bad_ifc_config.json"
    cfg_path.write_text("{not json}", encoding="utf-8")

    with pytest.raises(ValueError, match="ifc config file is not valid JSON"):
        Agent(
            model=LocalModel(name="local"),
            concrete_tools=concrete_tools,
            tool_implementations={
                "concat_text": concat_text,
                "uppercase_text": uppercase_text,
            },
            ifc_config_path=str(cfg_path),
        )


def test_agent_loads_relative_ifc_config_from_configuration_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    concrete_tools = _load_concrete_tools()
    config_dir = tmp_path / "configuration"
    config_dir.mkdir()
    cfg_path = config_dir / "custom.json"
    cfg = {
        "lattice": {
            "confidentiality": {"labels": ["public"], "flows_to": []},
            "integrity": {"labels": ["trusted"], "flows_to": []},
        },
        "tool_policies": {
            "concat_text": {
                "input": {"confidentiality": "public", "integrity": "trusted"},
                "output": {"confidentiality": "public", "integrity": "trusted"},
            },
            "uppercase_text": {
                "input": {"confidentiality": "public", "integrity": "trusted"},
                "output": {"confidentiality": "public", "integrity": "trusted"},
            },
        },
    }
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    monkeypatch.setattr(agent_utils, "default_ifc_config_dir", lambda: config_dir)

    agent = Agent(
        model=LocalModel(name="local"),
        concrete_tools=concrete_tools,
        tool_implementations={
            "concat_text": concat_text,
            "uppercase_text": uppercase_text,
        },
        ifc_config_path="custom.json",
    )

    assert agent._executor.ifc_lattice == cfg["lattice"]


def test_agent_uses_default_ifc_config_when_present(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    concrete_tools = _load_concrete_tools()
    config_dir = tmp_path / "configuration"
    config_dir.mkdir()
    cfg = {
        "lattice": {
            "confidentiality": {"labels": ["public"], "flows_to": []},
            "integrity": {"labels": ["trusted"], "flows_to": []},
        },
        "tool_policies": {
            "concat_text": {
                "input": {"confidentiality": "public", "integrity": "trusted"},
                "output": {"confidentiality": "public", "integrity": "trusted"},
            },
            "uppercase_text": {
                "input": {"confidentiality": "public", "integrity": "trusted"},
                "output": {"confidentiality": "public", "integrity": "trusted"},
            },
        },
        "query_label": {"confidentiality": "public", "integrity": "trusted"},
    }
    (config_dir / "default.json").write_text(json.dumps(cfg), encoding="utf-8")
    monkeypatch.setattr(agent_utils, "default_ifc_config_dir", lambda: config_dir)

    agent = Agent(
        model=LocalModel(name="local"),
        concrete_tools=concrete_tools,
        tool_implementations={
            "concat_text": concat_text,
            "uppercase_text": uppercase_text,
        },
    )

    assert agent._executor.ifc_lattice == cfg["lattice"]
    assert agent._executor.ifc_query_label == cfg["query_label"]


def test_agent_can_disable_default_ifc_config_lookup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    concrete_tools = _load_concrete_tools()
    config_dir = tmp_path / "configuration"
    config_dir.mkdir()
    cfg = {
        "lattice": {
            "confidentiality": {"labels": ["internal"], "flows_to": []},
            "integrity": {"labels": ["trusted"], "flows_to": []},
        },
        "tool_policies": {
            "concat_text": {
                "input": {"confidentiality": "internal", "integrity": "trusted"},
                "output": {"confidentiality": "internal", "integrity": "trusted"},
            },
            "uppercase_text": {
                "input": {"confidentiality": "internal", "integrity": "trusted"},
                "output": {"confidentiality": "internal", "integrity": "trusted"},
            },
        },
    }
    (config_dir / "default.json").write_text(json.dumps(cfg), encoding="utf-8")
    monkeypatch.setattr(agent_utils, "default_ifc_config_dir", lambda: config_dir)

    agent = Agent(
        model=LocalModel(name="local"),
        concrete_tools=concrete_tools,
        tool_implementations={
            "concat_text": concat_text,
            "uppercase_text": uppercase_text,
        },
        use_default_ifc_config=False,
    )

    assert agent._executor.ifc_lattice == {
        "confidentiality": {"labels": ["public"], "flows_to": []},
        "integrity": {"labels": ["trusted"], "flows_to": []},
    }
