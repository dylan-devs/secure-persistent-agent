from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from agent.loading import FILE_TOOL_IMPL_MODULE, load_tool_module
from dsl.registry import resolve_docker_transport


REPO_ROOT = Path(__file__).resolve().parents[2]
RUNNER_SCRIPT = REPO_ROOT / "tool_runner" / "docker_tool_runner.py"


def test_standalone_runner_invokes_mounted_impl(tmp_path: Path) -> None:
    """Run the stdlib runner without importing the dsl package."""
    impl = tmp_path / "mounted_tool_0.py"
    impl.write_text(
        "def concat_text(*, left='', right=''):\n"
        "    return {'text': f'{left}{right}'}\n",
        encoding="utf-8",
    )
    env = os.environ.copy()
    env["TOOL_RUNNER_REGISTRY_JSON"] = json.dumps(
        {"concat_text": "mounted_tool_0:concat_text"}
    )
    env["PYTHONPATH"] = str(tmp_path)
    completed = subprocess.run(
        [sys.executable, str(RUNNER_SCRIPT)],
        input=json.dumps(
            {"tool_name": "concat_text", "inputs": {"left": "hello ", "right": "world"}}
        ),
        text=True,
        capture_output=True,
        check=False,
        env=env,
        cwd=str(REPO_ROOT),
    )
    assert completed.returncode == 0, completed.stderr
    payload = json.loads(completed.stdout)
    assert payload == {"ok": True, "result": {"text": "hello world"}}


def test_standalone_runner_does_not_import_dsl_package(tmp_path: Path) -> None:
    """Smoke: runner script has no dsl dependency at import time."""
    source = RUNNER_SCRIPT.read_text(encoding="utf-8")
    assert "import dsl" not in source
    assert "from dsl" not in source

    env = os.environ.copy()
    env["TOOL_RUNNER_REGISTRY_JSON"] = json.dumps(
        {"concat_text": "mounted_tool_0:concat_text"}
    )
    env["PYTHONPATH"] = str(tmp_path)
    # Missing tool module -> ok:false, but process must start without dsl/jsonschema.
    completed = subprocess.run(
        [sys.executable, str(RUNNER_SCRIPT)],
        input=json.dumps({"tool_name": "concat_text", "inputs": {}}),
        text=True,
        capture_output=True,
        check=False,
        env=env,
        cwd=str(tmp_path),
    )
    assert completed.returncode == 0
    payload = json.loads(completed.stdout)
    assert payload["ok"] is False
    assert "jsonschema" not in payload["error"].lower()


def test_resolve_docker_transport_for_file_loaded_module(tmp_path: Path) -> None:
    impl = tmp_path / "user_impls.py"
    impl.write_text(
        "def web_search(*, query: str):\n"
        "    return {'query_normalized': query, 'results': []}\n",
        encoding="utf-8",
    )
    load_tool_module(module_name="ignored", module_file=str(impl))
    remapped, mounts = resolve_docker_transport(
        {"web_search": f"{FILE_TOOL_IMPL_MODULE}:web_search"}
    )
    assert remapped == {"web_search": "mounted_tool_0:web_search"}
    assert mounts[0][0] == str(impl.resolve())
    assert mounts[0][1] == "/app/mounted_tools/mounted_tool_0.py"
