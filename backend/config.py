"""Shared paths + settings. Works both locally (schema.py / data one folder up) and in the
GitHub repo (everything at the root).

Live replay (backend/live): two environment variables point every agent at a time slice instead of the
full run, without changing any agent: LOGPULSE_OUT (output folder, default data/processed) and
LOGPULSE_EVENTS (events parquet to read, for every dataset)."""
import os
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
BASES = [ROOT, ROOT.parent]
for _b in BASES:
    if (_b / "schema.py").exists() and str(_b) not in sys.path:
        sys.path.insert(0, str(_b))

import schema  # noqa: E402  (team contract)

OUT = Path(os.environ["LOGPULSE_OUT"]) if os.environ.get("LOGPULSE_OUT") else ROOT / "data" / "processed"
EVENTS_FILES = {"bgl": "events_bgl.parquet", "openstack": "events.parquet"}
ENTITIES_FILES = {"openstack": "entities.parquet"}


def find(name: str) -> Path | None:
    for b in BASES:
        for p in (b / name, b / "data" / "processed" / name):
            if p.exists():
                return p
    return None


def events_path(dataset: str) -> Path:
    if os.environ.get("LOGPULSE_EVENTS"):
        return Path(os.environ["LOGPULSE_EVENTS"])
    p = find(EVENTS_FILES.get(dataset, f"events_{dataset}.parquet"))
    if p is None:
        raise FileNotFoundError(f"No events parquet for {dataset}; run its adapter first.")
    return p


def settings(dataset: str) -> dict:
    cfg = yaml.safe_load((ROOT / "configs" / "analysis.yaml").read_text(encoding="utf-8"))
    out = dict(cfg["defaults"])
    out.update(cfg.get("datasets", {}).get(dataset, {}))
    return out
