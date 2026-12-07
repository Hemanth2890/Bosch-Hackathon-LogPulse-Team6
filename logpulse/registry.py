"""Dataset registry: loads system profiles from configs/datasets.yaml."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
REGISTRY_PATH = PROJECT_ROOT / "configs" / "datasets.yaml"


@dataclass
class Profile:
    key: str
    cfg: dict[str, Any]
    defaults: dict[str, Any] = field(default_factory=dict)

    def __getitem__(self, item):
        return self.cfg[item]

    def get(self, item, default=None):
        return self.cfg.get(item, default)

    def setting(self, item, default=None):
        """Per-dataset override, else registry default."""
        return self.cfg.get(item, self.defaults.get(item, default))

    @property
    def name(self) -> str:
        return self.cfg.get("name", self.key)

    def sample_file(self) -> Path:
        return PROJECT_ROOT / self.cfg["sample_path"]

    def full_files(self) -> list[Path]:
        return [PROJECT_ROOT / p for p in self.cfg.get("full_paths", [])]

    def has_full_data(self) -> bool:
        files = self.full_files()
        return bool(files) and all(p.exists() for p in files)

    def resolve_files(self, source: str) -> list[Path]:
        """source: 'sample' | 'full' | 'auto' (full if downloaded, else sample)."""
        if source == "full" or (source == "auto" and self.has_full_data()):
            missing = [p for p in self.full_files() if not p.exists()]
            if missing:
                raise FileNotFoundError(
                    f"{self.key}: full data missing: {', '.join(map(str, missing))}. "
                    "Run scripts/download_full.py first."
                )
            return self.full_files()
        return [self.sample_file()]


def load_registry(path: Path = REGISTRY_PATH) -> dict[str, Profile]:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    defaults = raw.get("defaults", {})
    return {k: Profile(k, v, defaults) for k, v in raw["datasets"].items()}


def get_profile(key: str) -> Profile:
    reg = load_registry()
    if key not in reg:
        raise KeyError(f"Unknown system '{key}'. Known: {', '.join(reg)}")
    return reg[key]
