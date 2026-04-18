from __future__ import annotations

from typing import Any

from .errors import DSLConfigError
from .ifc.lattice import Poset
from .ifc.policies import ToolPolicyStore
from .references import ReferenceStore
from .types import DSLRuntimeConfig, QLLMConfig


def _parse_lattice_dimension(data: Any, *, field_name: str) -> dict[str, set[str]]:
    if not isinstance(data, dict):
        raise DSLConfigError(f"{field_name} must be an object with 'labels' and 'flows_to'")

    labels = data.get("labels")
    flows_to = data.get("flows_to")
    if not isinstance(labels, list) or not labels:
        raise DSLConfigError(f"{field_name}.labels must be a non-empty list of labels")
    if not isinstance(flows_to, list):
        raise DSLConfigError(f"{field_name}.flows_to must be a list of [lower, higher] pairs")

    normalized: list[str] = []
    for label in labels:
        if not isinstance(label, str) or not label.strip():
            raise DSLConfigError(f"{field_name}.labels must contain non-empty strings")
        normalized.append(label.strip())
    if len(set(normalized)) != len(normalized):
        raise DSLConfigError(f"{field_name}.labels must be unique")

    parsed: dict[str, set[str]] = {label: set() for label in normalized}
    for idx, edge in enumerate(flows_to):
        if not isinstance(edge, list) or len(edge) != 2:
            raise DSLConfigError(f"{field_name}.flows_to[{idx}] must be [lower, higher]")
        lower_raw, higher_raw = edge
        if not isinstance(lower_raw, str) or not lower_raw.strip():
            raise DSLConfigError(f"{field_name}.flows_to[{idx}][0] must be a non-empty label")
        if not isinstance(higher_raw, str) or not higher_raw.strip():
            raise DSLConfigError(f"{field_name}.flows_to[{idx}][1] must be a non-empty label")
        lower = lower_raw.strip()
        higher = higher_raw.strip()
        if lower not in parsed or higher not in parsed:
            raise DSLConfigError(f"{field_name}.flows_to[{idx}] references unknown labels")
        parsed[higher].add(lower)

    poset = Poset.from_order(parsed)
    labels_set = set(parsed)
    for left in labels_set:
        for right in labels_set:
            # Antisymmetry: if left <= right and right <= left, they must be equal.
            if left != right and poset.leq(left, right) and poset.leq(right, left):
                raise DSLConfigError(f"{field_name} order is not antisymmetric")

    for left in labels_set:
        for right in labels_set:
            try:
                poset.join(left, right)
                poset.meet(left, right)
            except DSLConfigError as exc:
                raise DSLConfigError(f"{field_name} is not a valid lattice: {exc}") from exc

    return parsed


def load_runtime_config(data: dict[str, Any]) -> DSLRuntimeConfig:
    """Load DSL runtime config from dict and validate cross-references."""
    if not isinstance(data, dict):
        raise DSLConfigError("runtime config must be an object")

    lattice_cfg = data.get("lattice")
    if not isinstance(lattice_cfg, dict):
        raise DSLConfigError("config.lattice must be an object")
    confidentiality_order = _parse_lattice_dimension(
        lattice_cfg.get("confidentiality"),
        field_name="lattice.confidentiality",
    )
    integrity_order = _parse_lattice_dimension(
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

    def _parse_schema_registry(field_name: str) -> dict[str, dict[str, Any]]:
        registry_cfg = data.get(field_name, {})
        if not isinstance(registry_cfg, dict):
            raise DSLConfigError(f"config.{field_name} must be an object")
        registry: dict[str, dict[str, Any]] = {}
        for tool_name, schema in registry_cfg.items():
            if not isinstance(schema, dict):
                raise DSLConfigError(f"{field_name}['{tool_name}'] must be an object")
            registry[str(tool_name)] = schema
        return registry

    concrete_tool_input_schemas = _parse_schema_registry("concrete_tool_input_schemas")
    concrete_tool_output_schemas = _parse_schema_registry("concrete_tool_output_schemas")
    abstract_tool_input_schemas = _parse_schema_registry("abstract_tool_input_schemas")
    abstract_tool_output_schemas = _parse_schema_registry("abstract_tool_output_schemas")

    # Backwards compatibility for callers still using the old key.
    legacy_tool_output_schemas = _parse_schema_registry("tool_output_schemas")
    if legacy_tool_output_schemas and not concrete_tool_output_schemas:
        concrete_tool_output_schemas = dict(legacy_tool_output_schemas)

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

    planning_mode = str(data.get("planning_mode", "concrete")).strip().lower() or "concrete"
    if planning_mode not in {"concrete", "abstract"}:
        raise DSLConfigError("config.planning_mode must be 'concrete' or 'abstract'")

    tool_mapping_registry_cfg = data.get("tool_mapping_registry", {})
    if not isinstance(tool_mapping_registry_cfg, dict):
        raise DSLConfigError("config.tool_mapping_registry must be an object")
    tool_mapping_registry: dict[str, dict[str, Any]] = {}
    for tool_name, mapping in tool_mapping_registry_cfg.items():
        if not isinstance(mapping, dict):
            raise DSLConfigError(f"tool_mapping_registry['{tool_name}'] must be an object")
        tool_mapping_registry[str(tool_name)] = mapping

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
        concrete_tool_input_schemas=concrete_tool_input_schemas,
        concrete_tool_output_schemas=concrete_tool_output_schemas,
        abstract_tool_input_schemas=abstract_tool_input_schemas,
        abstract_tool_output_schemas=abstract_tool_output_schemas,
        tool_output_schemas=concrete_tool_output_schemas,
        qllm=QLLMConfig(
            provider=provider,
            model=model,
            enforce_output_schema=bool(qllm_cfg.get("enforce_output_schema", True)),
            options=qllm_cfg.get("options", {}) if isinstance(qllm_cfg.get("options"), dict) else {},
        ),
        references=references.artifacts,
        planning_mode=planning_mode,
        tool_mapping_registry=tool_mapping_registry,
    )
