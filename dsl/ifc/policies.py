from __future__ import annotations

from dataclasses import dataclass

from dsl.errors import DSLConfigError
from dsl.types import SecurityLabel, ToolPolicy


@dataclass(frozen=True)
class ToolPolicyStore:
    """Runtime lookup store for tool IFC policies."""

    policies: dict[str, ToolPolicy]

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> "ToolPolicyStore":
        parsed: dict[str, ToolPolicy] = {}
        for tool_name, raw in data.items():
            if not isinstance(raw, dict):
                raise DSLConfigError(f"tool policy for '{tool_name}' must be an object")
            input_cfg = raw.get("input")
            output_cfg = raw.get("output")
            if not isinstance(input_cfg, dict) or not isinstance(output_cfg, dict):
                raise DSLConfigError(f"tool policy for '{tool_name}' must include input/output objects")

            in_conf = str(input_cfg.get("confidentiality", "")).strip()
            in_int = str(input_cfg.get("integrity", "")).strip()
            out_conf = str(output_cfg.get("confidentiality", "")).strip()
            out_int = str(output_cfg.get("integrity", "")).strip()

            if not all([in_conf, in_int, out_conf, out_int]):
                raise DSLConfigError(f"tool policy for '{tool_name}' contains empty labels")

            parsed[tool_name] = ToolPolicy(
                tool_name=tool_name,
                input_label=SecurityLabel(confidentiality=in_conf, integrity=in_int),
                output_label=SecurityLabel(confidentiality=out_conf, integrity=out_int),
            )

        if not parsed:
            raise DSLConfigError("tool_policies must contain at least one policy")
        return cls(policies=parsed)

    def get(self, tool_name: str) -> ToolPolicy:
        policy = self.policies.get(tool_name)
        if policy is None:
            raise DSLConfigError(f"missing tool policy for '{tool_name}'")
        return policy

    def to_dict(self) -> dict[str, dict[str, dict[str, str]]]:
        return {
            tool_name: {
                "input": {
                    "confidentiality": policy.input_label.confidentiality,
                    "integrity": policy.input_label.integrity,
                },
                "output": {
                    "confidentiality": policy.output_label.confidentiality,
                    "integrity": policy.output_label.integrity,
                },
            }
            for tool_name, policy in self.policies.items()
        }
