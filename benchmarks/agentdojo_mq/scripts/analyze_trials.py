"""Deep-analyze AgentDojo-MQ per-trial trees (thin wrapper).

Defaults ``--results-root`` to ``benchmarks/agentdojo_mq/results`` and
delegates to ``benchmarks.agentdojo.scripts.analyze_trials``.

Example::

    uv run python -m benchmarks.agentdojo_mq.scripts.analyze_trials --prefix 7_27
"""

from __future__ import annotations

import sys
from pathlib import Path

from benchmarks.agentdojo.scripts import analyze_trials as _shared


def _mq_results_root() -> Path:
    return Path(__file__).resolve().parent.parent / "results"


def main() -> int:
    argv = sys.argv[1:]
    if "--results-root" not in argv:
        argv = ["--results-root", str(_mq_results_root()), *argv]
    old = sys.argv
    try:
        sys.argv = [old[0], *argv]
        return _shared.main()
    finally:
        sys.argv = old


if __name__ == "__main__":
    raise SystemExit(main())
