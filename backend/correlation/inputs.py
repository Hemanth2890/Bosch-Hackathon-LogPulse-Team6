"""Inputs for the Correlation Agent, read from what the Log Analysis Agent (Agent 1) wrote.

Lookup order (first file that exists and is real Parquet wins):
  anomalies     data/processed/<ds>/anomalies.parquet   -> data/published/<ds>/anomalies.parquet
  events        full events file (backend.config)        -> data/published/<ds>/events.parquet
  ground truth  data/processed/<ds>/incidents.parquet    -> data/published/<ds>/ground_truth.parquet
  entities      data/processed/<ds>/entities.parquet     -> data/published/<ds>/entities.parquet

The events must be the SAME file Agent 1 used: evidence event_ids are line numbers of that file.
The published events hold only the evidence lines +-10 lines, so timelines are thinner with them
(`events_coverage` = "evidence_only"); with the full file they are complete ("full").
"""
import json
from pathlib import Path

import pandas as pd
import yaml

from backend.config import OUT, ROOT, events_path

PUBLISHED = ROOT / "data" / "published"
_LOOKUPS: dict = {}   # id(events frame) -> {"pos": event_id -> row, "entity_rows": entity -> rows}
EVENT_COLS = ["event_id", "ts", "service", "component", "host", "rack", "midplane", "level", "severity",
              "template_id", "template", "entity_id", "latency_ms", "duration_kind"]


def is_parquet(p: Path | None) -> bool:
    """True for a real Parquet file (not a missing file or a Git LFS pointer)."""
    if p is None or not Path(p).exists():
        return False
    with open(p, "rb") as f:
        return f.read(4) == b"PAR1"


def _first(*paths) -> Path | None:
    return next((Path(p) for p in paths if is_parquet(p)), None)


def correlation_settings(dataset: str) -> dict:
    cfg = yaml.safe_load((ROOT / "configs" / "correlation.yaml").read_text(encoding="utf-8"))
    out = dict(cfg["defaults"])
    out.update(cfg.get("datasets", {}).get(dataset, {}))
    return out


def load_anomalies(dataset: str) -> tuple[pd.DataFrame, Path]:
    p = _first(OUT / dataset / "anomalies.parquet", PUBLISHED / dataset / "anomalies.parquet")
    if p is None:
        raise FileNotFoundError(f"No anomalies for {dataset}: run `python -m backend.agents.log_analysis_agent {dataset}` first.")
    a = pd.read_parquet(p)
    a["start"], a["end"] = pd.to_datetime(a["start"]), pd.to_datetime(a["end"])
    a["evidence"] = a["evidence_event_ids"].map(lambda s: json.loads(s) if isinstance(s, str) and s else [])
    return a.sort_values("start").reset_index(drop=True), p


def load_events(dataset: str) -> tuple[pd.DataFrame, Path, str]:
    full = None
    try:
        full = events_path(dataset)
    except FileNotFoundError:
        pass
    if is_parquet(full):
        p, coverage = full, "full"
    elif is_parquet(PUBLISHED / dataset / "events.parquet"):
        p, coverage = PUBLISHED / dataset / "events.parquet", "evidence_only"
    else:
        raise FileNotFoundError(f"No events parquet for {dataset} (full file missing or a Git LFS pointer: run `git lfs pull`).")
    import pyarrow.parquet as pq
    have = set(pq.read_schema(p).names)
    df = pd.read_parquet(p, columns=[c for c in EVENT_COLS if c in have])
    for c in EVENT_COLS:
        if c not in df.columns:
            df[c] = None
    for c in ("service", "component", "host", "rack", "midplane", "level", "template_id", "template", "duration_kind"):
        df[c] = df[c].astype("category")              # compact in memory; slices are turned back into plain values
    df["event_id"] = df["event_id"].astype(object)
    df["severity"] = df["severity"].astype("int8")
    df["ts"] = pd.to_datetime(df["ts"]).astype("datetime64[ns]")
    df = df.sort_values(["ts", "event_id"], kind="stable").reset_index(drop=True)
    df["entity_id"] = df["entity_id"].astype(object)
    # fast lookups (row positions), so no step has to scan millions of rows per incident
    has = df["entity_id"].notna().to_numpy()
    _LOOKUPS[id(df)] = {
        "ts": df["ts"].to_numpy(),
        "pos": pd.Index(df["event_id"].to_numpy(dtype=object)),
        "entity_rows": (pd.Series(df.index[has], index=df.loc[has, "entity_id"].astype(str).to_numpy())
                        .groupby(level=0).agg(list).to_dict())}
    return df, p, coverage


def plain(part: pd.DataFrame) -> pd.DataFrame:
    """A small slice of the events with categorical columns turned into plain values
    (counting on a slice must not carry the full frame's 69,000 host categories)."""
    out = part.copy()
    for c in out.columns:
        if isinstance(out[c].dtype, pd.CategoricalDtype):
            out[c] = out[c].astype(object)
    return out


def rows_by_id(ev: pd.DataFrame, ids) -> pd.DataFrame:
    """Event rows for a list of event_ids (unknown ids are skipped)."""
    pos = _LOOKUPS.get(id(ev), {}).get("pos")
    if pos is None:
        return plain(ev[ev["event_id"].isin(list(ids))])
    hit = pos.get_indexer(list(ids))
    return plain(ev.iloc[sorted(set(hit[hit >= 0].tolist()))])


def ts_array(ev: pd.DataFrame):
    """The events' ts as a numpy datetime64[ns] array (cached for the full frame)."""
    a = _LOOKUPS.get(id(ev), {}).get("ts")
    return a if a is not None else ev["ts"].to_numpy(dtype="datetime64[ns]")


def rows_by_entity(ev: pd.DataFrame, ents) -> pd.DataFrame:
    """Event rows of the given VMs / entities."""
    idx = _LOOKUPS.get(id(ev), {}).get("entity_rows")
    if idx is None:
        return plain(ev[ev["entity_id"].astype(object).isin(list(ents))])
    rows = sorted({r for e in ents for r in idx.get(str(e), [])})
    return plain(ev.iloc[rows])


def load_ground_truth(dataset: str) -> pd.DataFrame:
    p = _first(OUT / dataset / "incidents.parquet", PUBLISHED / dataset / "ground_truth.parquet")
    return pd.read_parquet(p) if p else pd.DataFrame()


def load_entities(dataset: str) -> pd.DataFrame:
    p = _first(OUT / dataset / "entities.parquet", PUBLISHED / dataset / "entities.parquet")
    return pd.read_parquet(p) if p else pd.DataFrame()
