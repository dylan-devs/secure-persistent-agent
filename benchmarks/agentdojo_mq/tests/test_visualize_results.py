from __future__ import annotations

from benchmarks.agentdojo.scripts import visualize_results as sq_visualize
from benchmarks.agentdojo_mq.scripts import visualize_results as mq_visualize


def test_mq_visualize_delegates_to_shared_script() -> None:
    assert mq_visualize._shared is sq_visualize
    assert hasattr(mq_visualize._shared, "_suites_present")
    assert hasattr(mq_visualize._shared, "_row_for_suite")
