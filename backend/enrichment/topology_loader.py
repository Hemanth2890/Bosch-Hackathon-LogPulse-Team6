from pathlib import Path
from typing import Any

import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def load_topology_config(config_path: str | Path) -> dict[str, Any]:
    """
    Load a dataset-specific topology YAML configuration.
    """

    path = Path(config_path)

    if not path.is_absolute():
        path = PROJECT_ROOT / path

    if not path.exists():
        raise FileNotFoundError(
            f"Topology configuration not found: {path}"
        )

    with path.open("r", encoding="utf-8") as file:
        config = yaml.safe_load(file) or {}

    if not isinstance(config, dict):
        raise ValueError("Topology configuration must be a YAML mapping.")

    config.setdefault("dataset", "unknown")
    config.setdefault("component_fields", ["component", "source"])
    config.setdefault("defaults", {})
    config.setdefault("components", {})

    if not isinstance(config["components"], dict):
        raise ValueError("'components' must be a mapping in the YAML file.")

    return config