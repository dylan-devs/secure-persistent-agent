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
