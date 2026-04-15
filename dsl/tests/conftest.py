from __future__ import annotations

import pytest

from dsl.runtime import DSLRuntime


class FakeQLLMClient:
    def generate_structured(self, *, prompt, inputs, output_schema, config):
        text = " ".join(str(item) for item in inputs)
        return {"summary": f"{prompt}: {text}".strip()}

@pytest.fixture
def runtime() -> DSLRuntime:
    return DSLRuntime(qllm_client=FakeQLLMClient())
