from typing import Any

import pandas as pd

from backend.enrichment.topology_loader import load_topology_config


def _is_empty(value: Any) -> bool:
    if value is None:
        return True

    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def _normalise_identifier(value: Any) -> str:
    if _is_empty(value):
        return ""

    return str(value).strip().lower()


def _find_component(
    record: dict,
    component_fields: list[str]
) -> str | None:
    """
    Find the first available component identifier
    from the configured normalized-schema fields.
    """

    for field in component_fields:
        value = record.get(field)

        if not _is_empty(value) and str(value).strip():
            return str(value).strip()

    return None


def _find_mapping(
    component: str | None,
    component_mappings: dict
) -> dict | None:
    """
    Match a component identifier against the YAML mappings.
    Matching is case-insensitive.
    """

    if not component:
        return None

    target = _normalise_identifier(component)

    for configured_name, details in component_mappings.items():
        if _normalise_identifier(configured_name) == target:
            return details or {}

    return None


def enrich_record(
    record: dict,
    config: dict
) -> dict:
    """
    Add topology information to one normalized log record.

    Original record fields are preserved.
    """

    enriched = record.copy()

    component_fields = config.get(
        "component_fields",
        ["component", "source"]
    )

    defaults = config.get("defaults", {})
    component_mappings = config.get("components", {})

    component = _find_component(
        enriched,
        component_fields
    )

    mapping = _find_mapping(
        component,
        component_mappings
    )

    if mapping is None:
        mapping = {}
        topology_match = False
        topology_source = "default"
    else:
        topology_match = True
        topology_source = "configured"

    # Preserve an existing component field.
    # If missing, populate it from the identified source field.
    if _is_empty(enriched.get("component")) and component:
        enriched["component"] = component

    enriched["topology_component"] = component or "unknown"

    fields_to_enrich = [
        "service",
        "component_role",
        "layer",
        "environment",
        "dependencies",
    ]

    for field in fields_to_enrich:
        default_value = defaults.get(
            field,
            [] if field == "dependencies" else "unknown"
        )

        value = mapping.get(field, default_value)

        # Avoid sharing mutable lists between records.
        if isinstance(value, list):
            value = value.copy()

        enriched[f"topology_{field}"] = value

    enriched["topology_match"] = topology_match
    enriched["topology_source"] = topology_source
    enriched["topology_dataset"] = config.get(
        "dataset",
        "unknown"
    )

    return enriched


def enrich_records(
    records: pd.DataFrame | list[dict],
    config_path: str
) -> pd.DataFrame | list[dict]:
    """
    Enrich a DataFrame or list of normalized log records.
    Returns the same general input type.
    """

    config = load_topology_config(config_path)

    if isinstance(records, pd.DataFrame):
        enriched_records = [
            enrich_record(record, config)
            for record in records.to_dict(orient="records")
        ]

        return pd.DataFrame(enriched_records)

    if isinstance(records, list):
        return [
            enrich_record(record, config)
            for record in records
        ]

    raise TypeError(
        "records must be a pandas DataFrame or a list of dictionaries."
    )


def enrich_dataset(
    records: pd.DataFrame | list[dict],
    dataset: str
) -> pd.DataFrame | list[dict]:
    """
    Select the topology configuration based on dataset name.
    """

    dataset_configs = {
        "BGL": "data/metadata/topology/bgl_topology.yaml",
        "OpenStack": "data/metadata/topology/openstack_topology.yaml",
    }

    config_path = dataset_configs.get(dataset)

    if config_path is None:
        raise ValueError(
            f"No topology configuration registered for: {dataset}"
        )

    return enrich_records(records, config_path)