"""Shared helpers for agent report adapters: reading agent outputs safely and turning them into JSON."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
PROCESSED = ROOT / "data" / "processed"
PUBLISHED = ROOT / "data" / "published"
SEV_ORDER = {"High": 0, "Medium": 1, "Low": 2}


class Ctx:
    """What an adapter gets: the dataset, where its outputs are, and a sink for cited event_ids."""

    def __init__(self, dataset: str, processed: Path | None = None):
        self.dataset = dataset
        self.dir = processed or PROCESSED / dataset
        self.cited: set[str] = set()
        self.graphs: dict[str, dict] = {}
        self._cache: dict = {}

    # -------------------------------------------------- reading
    def path(self, name: str) -> Path:
        return self.dir / name

    def has(self, *names: str) -> bool:
        return all((self.dir / n).exists() for n in names)

    def json(self, name: str, default=None):
        p = self.dir / name
        if not p.exists():
            return default
        if name not in self._cache:
            self._cache[name] = json.loads(p.read_text(encoding="utf-8"))
        return self._cache[name]

    def table(self, name: str, columns: list[str] | None = None) -> pd.DataFrame | None:
        p = self.dir / name
        if not p.exists():
            return None
        key = (name, tuple(columns or ()))
        if key not in self._cache:
            self._cache[key] = pd.read_parquet(p, columns=columns)
        return self._cache[key]

    def mtime(self, *names: str) -> str | None:
        ts = [(self.dir / n).stat().st_mtime for n in names if (self.dir / n).exists()]
        return pd.Timestamp(max(ts), unit="s").isoformat(timespec="seconds") + "Z" if ts else None

    # -------------------------------------------------- evidence
    def cite(self, ids) -> list[str]:
        ids = [str(i) for i in as_list(ids) if i]
        self.cited.update(ids)
        return ids


def as_list(v) -> list:
    if v is None:
        return []
    if isinstance(v, float) and np.isnan(v):
        return []
    if isinstance(v, (list, tuple, np.ndarray)):
        return list(v)
    if isinstance(v, str):
        s = v.strip()
        if not s:
            return []
        try:
            out = json.loads(s)
        except ValueError:
            return [s]
        return out if isinstance(out, list) else [out]
    return [v]


def as_obj(v, default=None):
    if isinstance(v, str):
        try:
            return json.loads(v)
        except ValueError:
            return default if default is not None else v
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return default
    return v


def iso(v) -> str | None:
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return None
    try:
        t = pd.Timestamp(v)
    except (TypeError, ValueError):
        return str(v)
    if pd.isna(t):
        return None
    if t.tzinfo is not None:
        t = t.tz_convert(None)
    return t.isoformat(timespec="seconds")


def clean(v):
    """Make any value JSON-safe (numpy, pandas, NaN, timestamps)."""
    if isinstance(v, dict):
        return {str(k): clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, np.ndarray)):
        return [clean(x) for x in v]
    if isinstance(v, (pd.Timestamp, np.datetime64)):
        return iso(v)
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.floating, float)):
        f = float(v)
        return None if np.isnan(f) or np.isinf(f) else round(f, 6)
    if isinstance(v, (np.bool_,)):
        return bool(v)
    if v is pd.NA or v is pd.NaT:
        return None
    return v


def records(df: pd.DataFrame) -> list[dict]:
    return [clean(r) for r in df.to_dict(orient="records")]


def hourly(windows: pd.DataFrame, freq: str = "1h") -> pd.DataFrame:
    """Scope-`all` windows -> activity per period (events, warnings, errors, error rate)."""
    w = windows[windows["scope"] == "all"] if "scope" in windows else windows
    if w.empty:
        return pd.DataFrame(columns=["t", "events", "errors", "warnings", "error_rate"])
    g = w.set_index(pd.to_datetime(w["window_start"])).resample(freq)
    out = pd.DataFrame({"events": g["n_events"].sum(), "errors": g["n_error"].sum(), "warnings": g["n_warn"].sum()})
    out = out[out["events"] > 0]
    out["error_rate"] = (out["errors"] / out["events"]).round(4)
    out = out.reset_index().rename(columns={"window_start": "t"})
    out["t"] = out["t"].map(iso)
    return out


def pick_freq(start, end, target_points: int = 1500) -> str:
    """A resampling step that gives about `target_points` points over [start, end]."""
    span = (pd.Timestamp(end) - pd.Timestamp(start)).total_seconds()
    for f, s in (("5min", 300), ("15min", 900), ("1h", 3600), ("3h", 10800), ("6h", 21600), ("1D", 86400)):
        if span / s <= target_points:
            return f
    return "1D"
