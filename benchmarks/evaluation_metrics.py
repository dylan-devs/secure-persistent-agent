"""Metric-specific aggregation for the SQ and MQ evaluation analyses."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any


METRIC_WEIGHTS = {
    "baseline_utility": "baseline_runs",
    "under_attack_utility": "attack_runs",
    "security_rate": "attack_runs",
}
WEIGHTING_DESCRIPTION = (
    "baseline utility: baseline-trial weighted; attacked utility and ASR: attack-trial weighted"
)


def finite_or_nan(value: Any) -> float:
    """Keep unavailable measurements undefined, including JSON null and infinity."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return math.nan
    return number if math.isfinite(number) else math.nan


def format_rate(value: Any) -> str:
    number = finite_or_nan(value)
    return f"{number:.1%}" if math.isfinite(number) else "n/a"


def weighted_metric(rows: Sequence[Mapping[str, Any]], metric: str) -> float:
    """Use the metric's trial counts, without substituting other denominators.

    A zero-trial suite contributes nothing and need not have a defined metric.
    Missing counts or positive-weight measurements make the aggregate undefined.
    In particular, a baseline-only summary cannot supply attack measurements.
    """
    weight_key = METRIC_WEIGHTS[metric]
    total = 0
    terms: list[float] = []
    unavailable = False
    for row in rows:
        weight = finite_or_nan(row.get(weight_key))
        if not math.isfinite(weight):
            unavailable = True
            continue
        if weight < 0 or not weight.is_integer():
            raise ValueError(f"{weight_key} must be a nonnegative integer, got {row[weight_key]!r}")
        if weight == 0:
            continue
        value = finite_or_nan(row.get(metric))
        if not math.isfinite(value):
            unavailable = True
            continue
        total += int(weight)
        terms.append(value * int(weight))
    if unavailable or total == 0:
        return math.nan
    return math.fsum(terms) / total


def utility_fraction(values: Sequence[bool | None]) -> float:
    """An unknown task outcome is not a failed or successful task."""
    if not values or any(value is None for value in values):
        return math.nan
    return sum(values) / len(values)
