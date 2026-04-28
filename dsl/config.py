from __future__ import annotations

from typing import Any

from .errors import DSLConfigError
from .ifc.lattice import Lattice
from .ifc.policies import ToolPolicyStore
from .references import ReferenceStore
from .types import (
    DEFAULT_DOCKER_TOOL_IMAGE,
    DSLRuntimeConfig,
    QLLMConfig,
    SecurityLabel,
    ToolExecutionConfig,
)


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

    try:
        Lattice.from_order(parsed)
    except DSLConfigError as exc:
        raise DSLConfigError(f"{field_name}: {exc}") from exc

    return parsed


def load_runtime_config(data: dict[str, Any]) -> DSLRuntimeConfig:
    """Load DSL runtime config from dict and validate cross-references."""
    if not isinstance(data, dict):
        raise DSLConfigError("runtime config must be an object")

    if "tool_execution" in data:
        raise DSLConfigError("config.tool_execution is no longer supported; use per-tool tool_policies.<tool>.execution")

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

    def _parse_tool_execution(
        raw: Any,
        *,
        field_name: str,
    ) -> ToolExecutionConfig:
        if raw is None:
            return ToolExecutionConfig(mode="in_process")
        if not isinstance(raw, dict):
            raise DSLConfigError(f"{field_name} must be an object")
        mode = str(raw.get("mode", "in_process")).strip().lower() or "in_process"
        if mode not in {"in_process", "docker"}:
            raise DSLConfigError(f"{field_name}.mode must be 'in_process' or 'docker'")
        timeout_raw = raw.get("timeout_sec", 30)
        if isinstance(timeout_raw, bool):
            raise DSLConfigError(f"{field_name}.timeout_sec must be a positive integer")
        try:
            timeout_sec = int(timeout_raw)
        except (TypeError, ValueError) as exc:
            raise DSLConfigError(f"{field_name}.timeout_sec must be a positive integer") from exc
        if timeout_sec <= 0:
            raise DSLConfigError(f"{field_name}.timeout_sec must be a positive integer")
        network = str(raw.get("network", "none")).strip() or "none"
        image_raw = raw.get("image")
        image = str(image_raw).strip() if image_raw is not None else None
        if mode == "docker" and not image:
            image = DEFAULT_DOCKER_TOOL_IMAGE
        return ToolExecutionConfig(mode=mode, image=image, timeout_sec=timeout_sec, network=network)

    tool_execution_policies: dict[str, ToolExecutionConfig] = {}
    for tool_name, policy_raw in tool_policies_cfg.items():
        if not isinstance(policy_raw, dict):
            raise DSLConfigError(f"tool policy for '{tool_name}' must be an object")
        policy_name = str(tool_name).strip()
        if not policy_name:
            raise DSLConfigError("config.tool_policies contains an empty tool name")
        tool_execution_policies[policy_name] = _parse_tool_execution(
            policy_raw.get("execution"),
            field_name=f"config.tool_policies['{policy_name}'].execution",
        )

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

    display_policy_cfg = data.get("display_policy")
    if not isinstance(display_policy_cfg, dict):
        raise DSLConfigError("config.display_policy must be an object")
    display_conf = str(display_policy_cfg.get("confidentiality", "")).strip()
    display_int = str(display_policy_cfg.get("integrity", "")).strip()
    if not display_conf or not display_int:
        raise DSLConfigError("display_policy.confidentiality and display_policy.integrity are required")
    if display_conf not in known_conf:
        raise DSLConfigError(f"unknown confidentiality label in display policy: {display_conf}")
    if display_int not in known_int:
        raise DSLConfigError(f"unknown integrity label in display policy: {display_int}")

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
        display_policy=SecurityLabel(confidentiality=display_conf, integrity=display_int),
        tool_registry={str(k): str(v) for k, v in tool_registry.items()},
        concrete_tool_input_schemas=concrete_tool_input_schemas,
        concrete_tool_output_schemas=concrete_tool_output_schemas,
        abstract_tool_input_schemas=abstract_tool_input_schemas,
        abstract_tool_output_schemas=abstract_tool_output_schemas,
        qllm=QLLMConfig(
            provider=provider,
            model=model,
            enforce_output_schema=bool(qllm_cfg.get("enforce_output_schema", True)),
            options=qllm_cfg.get("options", {}) if isinstance(qllm_cfg.get("options"), dict) else {},
        ),
        references=references.artifacts,
        tool_execution_policies=tool_execution_policies,
        planning_mode=planning_mode,
        tool_mapping_registry=tool_mapping_registry,
    )
