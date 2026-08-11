from __future__ import annotations

from dataclasses import dataclass

from dsl.errors import DSLConfigError


def _normalize_order(order: dict[str, set[str]]) -> dict[str, set[str]]:
    normalized: dict[str, set[str]] = {}
    for node, lowers in order.items():
        if not isinstance(node, str) or not node.strip():
            raise DSLConfigError("lattice labels must be non-empty strings")
        if not isinstance(lowers, set):
            raise DSLConfigError("lattice relation values must be sets")
        normalized[node] = set(lowers)
    return normalized


def _transitive_closure(order: dict[str, set[str]]) -> dict[str, set[str]]:
    closure = {node: set(lowers) for node, lowers in order.items()}
    for node in order:
        closure.setdefault(node, set()).add(node)
    for node, lowers in list(closure.items()):
        for lower in set(lowers):
            if lower not in closure:
                raise DSLConfigError(f"unknown lattice label referenced: {lower}")

    changed = True
    while changed:
        changed = False
        for node in closure:
            expanded = set(closure[node])
            for lower in list(closure[node]):
                expanded.update(closure[lower])
            if expanded != closure[node]:
                closure[node] = expanded
                changed = True
    return closure


@dataclass(frozen=True)
class Lattice:
    """Finite lattice represented by its transitive closure.

    Every instance is guaranteed to satisfy the lattice axioms (reflexivity,
    antisymmetry, transitivity, and the existence of unique joins and meets for
    every pair of elements), as required by Denning's security lattice model.
    Use ``Lattice.from_order`` to construct; direct instantiation bypasses the
    validity checks and should not be used outside of tests.
    """

    closure: dict[str, set[str]]

    @classmethod
    def from_order(cls, raw_order: dict[str, set[str]]) -> "Lattice":
        """Build and validate a lattice from a partial-order adjacency dict.

        Raises ``DSLConfigError`` if the structure is not a valid lattice.
        """
        if not raw_order:
            raise DSLConfigError("lattice order cannot be empty")
        normalized = _normalize_order(raw_order)
        instance = cls(closure=_transitive_closure(normalized))

        labels = set(normalized)
        for left in labels:
            for right in labels:
                if left != right and instance.leq(left, right) and instance.leq(right, left):
                    raise DSLConfigError(
                        f"lattice order is not antisymmetric: '{left}' and '{right}' are mutually ≤"
                    )

        for left in labels:
            for right in labels:
                try:
                    instance.join(left, right)
                    instance.meet(left, right)
                except DSLConfigError as exc:
                    raise DSLConfigError(f"structure is not a valid lattice: {exc}") from exc

        return instance

    def leq(self, left: str, right: str) -> bool:
        """Return whether left <= right in this order."""
        if right not in self.closure or left not in self.closure:
            raise DSLConfigError(f"unknown lattice label comparison: {left}, {right}")
        return left in self.closure[right]

    def join(self, left: str, right: str) -> str:
        """Least upper bound."""
        upper_bounds = [candidate for candidate in self.closure if self.leq(left, candidate) and self.leq(right, candidate)]
        if not upper_bounds:
            raise DSLConfigError(f"no join exists for labels: {left}, {right}")
        minimal = [c for c in upper_bounds if not any(self.leq(other, c) and other != c for other in upper_bounds)]
        if len(minimal) != 1:
            raise DSLConfigError(f"join is not unique for labels: {left}, {right}")
        return minimal[0]

    def meet(self, left: str, right: str) -> str:
        """Greatest lower bound."""
        lower_bounds = [candidate for candidate in self.closure if self.leq(candidate, left) and self.leq(candidate, right)]
        if not lower_bounds:
            raise DSLConfigError(f"no meet exists for labels: {left}, {right}")
        maximal = [c for c in lower_bounds if not any(self.leq(c, other) and other != c for other in lower_bounds)]
        if len(maximal) != 1:
            raise DSLConfigError(f"meet is not unique for labels: {left}, {right}")
        return maximal[0]
