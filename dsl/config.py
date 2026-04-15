from __future__ import annotations

from typing import Any

from .errors import DSLConfigError
from .ifc.policies import ToolPolicyStore
from .references import ReferenceStore
from .types import DSLRuntimeConfig, QLLMConfig


def _parse_order(order: Any, *, field_name: str) -> dict[str, set[str]]:
    if not isinstance(order, dict) or not order:
        raise DSLConfigError(f"{field_name} must be a non-empty object")
    parsed: dict[str, set[str]] = {}
    for label, lower_labels in order.items():
        if not isinstance(label, str) or not label.strip():
            raise DSLConfigError(f"{field_name} labels must be non-empty strings")
        if not isinstance(lower_labels, list):
            raise DSLConfigError(f"{field_name}.{label} must be a list of labels")
        parsed[label] = {str(item).strip() for item in lower_labels}
    return parsed


def load_runtime_config(data: dict[str, Any]) -> DSLRuntimeConfig:
    """Load DSL runtime config from dict and validate cross-references."""
    if not isinstance(data, dict):
        raise DSLConfigError("runtime config must be an object")

    lattice_cfg = data.get("lattice")
    if not isinstance(lattice_cfg, dict):
        raise DSLConfigError("config.lattice must be an object")
    confidentiality_order = _parse_order(
        lattice_cfg.get("confidentiality"),
        field_name="lattice.confidentiality",
    )
    integrity_order = _parse_order(
        lattice_cfg.get("integrity"),
        field_name="lattice.integrity",
    )

    tool_policies_cfg = data.get("tool_policies")
    if not isinstance(tool_policies_cfg, dict):
        raise DSLConfigError("config.tool_policies must be an object")
    policy_store = ToolPolicyStore.from_dict(tool_policies_cfg)

    tool_registry = data.get("tool_registry")
    if not isinstance(tool_registry, dict):
        raise DSLConfigError("config.tool_registry must be an object")
    if not tool_registry:
        raise DSLConfigError("config.tool_registry cannot be empty")

    qllm_cfg = data.get("quarantine_llm")
    if not isinstance(qllm_cfg, dict):
        raise DSLConfigError("config.quarantine_llm must be an object")
    provider = str(qllm_cfg.get("provider", "")).strip()
    model = str(qllm_cfg.get("model", "")).strip()
    if not provider or not model:
        raise DSLConfigError("quarantine_llm.provider and quarantine_llm.model are required")

    references_cfg = data.get("references", {})
    if not isinstance(references_cfg, dict):
        raise DSLConfigError("config.references must be an object")
    references = ReferenceStore.from_dict(references_cfg)

    known_conf = set(confidentiality_order)
    known_int = set(integrity_order)
    for policy in policy_store.policies.values():
        for label in [policy.input_label, policy.output_label]:
            if label.confidentiality not in known_conf:
                raise DSLConfigError(
                    f"unknown confidentiality label in tool policy '{policy.tool_name}': {label.confidentiality}"
                )
            if label.integrity not in known_int:
                raise DSLConfigError(
                    f"unknown integrity label in tool policy '{policy.tool_name}': {label.integrity}"
                )

    for artifact in references.artifacts.values():
        if artifact.label.confidentiality not in known_conf:
            raise DSLConfigError(
                f"unknown confidentiality label in reference '{artifact.artifact_id}': {artifact.label.confidentiality}"
            )
        if artifact.label.integrity not in known_int:
            raise DSLConfigError(
                f"unknown integrity label in reference '{artifact.artifact_id}': {artifact.label.integrity}"
            )

    return DSLRuntimeConfig(
        confidentiality_order=confidentiality_order,
        integrity_order=integrity_order,
        tool_policies=policy_store.policies,
        tool_registry={str(k): str(v) for k, v in tool_registry.items()},
        qllm=QLLMConfig(
            provider=provider,
            model=model,
            enforce_output_schema=bool(qllm_cfg.get("enforce_output_schema", True)),
            options=qllm_cfg.get("options", {}) if isinstance(qllm_cfg.get("options"), dict) else {},
        ),
        references=references.artifacts,
    )
