"""Data access for the LogPulse dashboard. Pages read data only through this module.

Source: data/published/<dataset>/, written by `python -m integration.publish`. Those files
follow integration/contract.py, so this module does not depend on which Agent produced them;
swapping the Agent means changing its adapter, not this file. Nothing here computes
detections; it reads and joins what the Agent published. There is no mock data and no silent fallback: a missing file raises
DataUnavailable and the page says so.

Settings (environment variable first, then Streamlit secrets):
    LOGPULSE_DATA_DIR       folder holding <dataset>/ outputs (default: data/published)
    LOGPULSE_FULL_EVENTS    "true" to search the full events parquet in the Log explorer
                            (local use; the files are too large for Streamlit Cloud)
    LOGPULSE_ADVISOR_URL    conversational Agent service, if one exists (POST {url}/advisor/ask)
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pandas as pd
import requests
import streamlit as st

REPO = Path(__file__).resolve().parents[1]
DATASETS = {
    "bgl": {"name": "BGL", "domain": "BlueGene/L supercomputer RAS log", "events_file": "events_bgl.parquet",
            "labels": "Every line is labelled (alert tag), so detection can be scored."},
    "openstack": {"name": "OpenStack", "domain": "Nova compute service logs", "events_file": "events.parquet",
                  "labels": "Labels mark 4 VMs with injected faults; most lines are unlabelled."},
}
EVENT_COLS = ["event_id", "ts", "service", "component", "host", "rack", "level", "severity", "template_id",
              "template", "message", "raw", "entity_id", "label", "label_type", "source_file", "line_no"]


class DataUnavailable(Exception):
    """A published output is missing or unreadable."""


class AdvisorError(Exception):
    """The Agent service failed or could not be reached."""


# ---------------------------------------------------------------- settings

def setting(name: str, default: str = "") -> str:
    v = os.environ.get(name)
    if v is None:
        try:
            v = st.secrets.get(name)
        except Exception:  # no secrets file
            v = None
    return default if v is None else str(v)


def data_dir() -> Path:
    p = Path(setting("LOGPULSE_DATA_DIR", "data/published"))
    return p if p.is_absolute() else REPO / p


def full_events_enabled() -> bool:
    return setting("LOGPULSE_FULL_EVENTS", "false").lower() in ("1", "true", "yes")


def advisor_url() -> str:
    return setting("LOGPULSE_ADVISOR_URL").rstrip("/")


def available() -> list[str]:
    return [d for d in DATASETS if (data_dir() / d / "manifest.json").exists()]


# ---------------------------------------------------------------- readers

def _path(ds: str, name: str) -> Path:
    p = data_dir() / ds / name
    if not p.exists():
        raise DataUnavailable(f"{name} for {DATASETS.get(ds, {}).get('name', ds)} has not been published. "
                              "Run python -m integration.publish.")
    return p


@st.cache_data(show_spinner=False)
def manifest(ds: str) -> dict:
    return json.loads(_path(ds, "manifest.json").read_text(encoding="utf-8"))


@st.cache_data(show_spinner=False)
def summary(ds: str) -> dict:
    return json.loads(_path(ds, "summary.json").read_text(encoding="utf-8"))


@st.cache_data(show_spinner=False)
def anomalies(ds: str) -> pd.DataFrame:
    a = pd.read_parquet(_path(ds, "anomalies.parquet"))
    for c in ("severity_breakdown", "reasons", "evidence_event_ids"):
        a[c] = a[c].map(json.loads)
    for c in ("services", "hosts", "racks", "features"):
        a[c] = a[c].map(json.loads)
    gt = ground_truth(ds)
    lb = lookback(ds)
    a["gt_incident"] = [_match_gt(s, e, gt, lb) for s, e in zip(a["start"], a["end"])]
    return a.sort_values("start", ascending=False).reset_index(drop=True)


@st.cache_data(show_spinner=False)
def windows(ds: str) -> pd.DataFrame:
    return pd.read_parquet(_path(ds, "windows.parquet"))


@st.cache_data(show_spinner=False)
def ground_truth(ds: str) -> pd.DataFrame:
    p = data_dir() / ds / "ground_truth.parquet"
    if not p.exists():
        return pd.DataFrame(columns=["incident_id", "start", "end", "services", "hosts", "entity_ids",
                                     "label_type", "n_events"])
    g = pd.read_parquet(p)
    for c in ("services", "hosts", "entity_ids"):
        g[c] = g[c].map(lambda s: json.loads(s) if isinstance(s, str) else [])
    return g.sort_values("start").reset_index(drop=True)


@st.cache_data(show_spinner=False)
def early_warnings(ds: str) -> pd.DataFrame:
    """Labelled incidents an Agent anomaly came before (optional file; empty when not published)."""
    p = data_dir() / ds / "early_warnings.parquet"
    if not p.exists():
        return pd.DataFrame(columns=["incident_id", "incident_start", "label_type", "warning_anomaly_id",
                                     "warning_start", "lead_min", "type"])
    return pd.read_parquet(p)


# ---------------------------------------------------------------- Day 2 agents (integration/publish_agents.py)

def _agent_missing(ds: str, what: str, cmd: str) -> DataUnavailable:
    return DataUnavailable(f"{what} for {DATASETS.get(ds, {}).get('name', ds)} has not been published. "
                           f"Run `{cmd}`, then `python -m integration.publish_agents {ds}`.")


@st.cache_data(show_spinner=False)
def agent_reports(ds: str) -> dict:
    """Status, evaluation and definition-of-done checks per Day 2 agent ({} when not published)."""
    p = data_dir() / ds / "agents.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


@st.cache_data(show_spinner=False)
def rca(ds: str) -> pd.DataFrame:
    p = data_dir() / ds / "rca.parquet"
    if not p.exists():
        raise _agent_missing(ds, "Root-cause analysis", f"python -m backend.agents.correlation_agent {ds}")
    r = pd.read_parquet(p)
    for c in ("anomaly_ids", "timeline", "root_causes", "evidence_event_ids"):
        r[c] = r[c].map(json.loads)
    for c in ("services", "hosts", "racks", "suspected_dependencies", "entity_ids"):
        r[c] = r[c].map(lambda v: json.loads(v) if isinstance(v, str) and v else ({} if c in ("services", "hosts", "racks") else []))
    return r.sort_values("start", ascending=False).reset_index(drop=True)


@st.cache_data(show_spinner=False)
def predictions(ds: str) -> pd.DataFrame:
    p = data_dir() / ds / "predictions.parquet"
    if not p.exists():
        raise _agent_missing(ds, "The risk forecast", f"python -m backend.agents.prediction_agent {ds}")
    r = pd.read_parquet(p)
    r["top_factors"] = r["top_factors"].map(json.loads)
    r["evidence_event_ids"] = r["evidence_event_ids"].map(lambda v: json.loads(v) if isinstance(v, str) and v else [])
    return r.sort_values("as_of").reset_index(drop=True)


@st.cache_data(show_spinner=False)
def recommendations(ds: str) -> pd.DataFrame:
    p = data_dir() / ds / "recommendations.parquet"
    if not p.exists():
        raise _agent_missing(ds, "Recommendations", f"python -m backend.agents.recommendation_agent {ds}")
    r = pd.read_parquet(p)
    r["evidence_event_ids"] = r["evidence_event_ids"].map(json.loads)
    return r.sort_values(["as_of", "source_id", "rank"], ascending=[False, True, True]).reset_index(drop=True)


@st.cache_data(show_spinner=False)
def entities(ds: str) -> pd.DataFrame:
    """Per-entity lifecycles, e.g. OpenStack VMs (optional file; empty when not published)."""
    p = data_dir() / ds / "entities.parquet"
    return pd.read_parquet(p) if p.exists() else pd.DataFrame()


@st.cache_data(show_spinner=False)
def published_events(ds: str) -> pd.DataFrame:
    return pd.read_parquet(_path(ds, "events.parquet"))


def lookback(ds: str) -> pd.Timedelta:
    return pd.Timedelta(seconds=float(summary(ds)["lookback_s"]))


def window(ds: str) -> str:
    return summary(ds)["window"]


def _match_gt(start, end, gt: pd.DataFrame, lb: pd.Timedelta) -> str | None:
    """Same rule as backend/evaluation/evaluate.py: overlap with [gt.start - lookback, gt.end]."""
    if gt.empty:
        return None
    hit = gt[(gt["start"] - lb <= end) & (gt["end"] >= start)]
    return None if hit.empty else str(hit["incident_id"].iloc[0])


# ---------------------------------------------------------------- derived views

@st.cache_data(show_spinner=False)
def incident_outcomes(ds: str) -> pd.DataFrame:
    """Per labelled incident: matched anomalies, whether detection came early, lead time.
    Mirrors backend/evaluation/evaluate._incident so numbers agree with the Agent's summary."""
    gt, a = ground_truth(ds), anomalies(ds)
    if gt.empty:
        return gt
    w = window(ds)
    step, lb = pd.Timedelta(w), lookback(ds)
    rows = []
    for g in gt.itertuples():
        m = a[(a["start"] <= g.end) & (a["end"] >= g.start - lb)]
        early = m[(m["kind"] == "window") & (m["start"] <= g.start.floor(w) - step)]
        lead = (g.start - early["start"].min()).total_seconds() if len(early) else None
        rows.append({"incident_id": g.incident_id, "anomaly_ids": m["anomaly_id"].tolist(),
                     "outcome": "early" if len(early) else ("detected" if len(m) else "missed"),
                     "lead_s": lead, "top_severity": _top_sev(m["severity"])})
    return gt.merge(pd.DataFrame(rows), on="incident_id")


def _top_sev(s: pd.Series) -> str | None:
    for v in ("High", "Medium", "Low"):
        if (s == v).any():
            return v
    return None


# ---------------------------------------------------------------- events

def events_scope() -> str:
    return "full" if full_events_enabled() else "published"


def _full_events_path(ds: str) -> Path:
    name = DATASETS[ds]["events_file"]
    for base in (REPO, REPO.parent):
        if (base / name).exists():
            return base / name
    raise DataUnavailable(f"{name} not found next to the repository. Turn off LOGPULSE_FULL_EVENTS.")


@st.cache_data(show_spinner=False, max_entries=32)
def search_events(ds: str, q: str = "", service: str = "", level: str = "", label: str = "any",
                  start: str = "", end: str = "", limit: int = 200, offset: int = 0) -> tuple[pd.DataFrame, int]:
    if full_events_enabled():
        import pyarrow.dataset as pads
        f = None
        dset = pads.dataset(_full_events_path(ds))
        conds = []
        if service:
            conds.append(pads.field("service") == service)
        if level:
            conds.append(pads.field("level") == level)
        if start:
            conds.append(pads.field("ts") >= pd.Timestamp(start))
        if end:
            conds.append(pads.field("ts") <= pd.Timestamp(end))
        for c in conds:
            f = c if f is None else f & c
        df = dset.to_table(columns=EVENT_COLS, filter=f).to_pandas()
    else:
        df = published_events(ds)
        if service:
            df = df[df["service"] == service]
        if level:
            df = df[df["level"] == level]
        if start:
            df = df[df["ts"] >= pd.Timestamp(start)]
        if end:
            df = df[df["ts"] <= pd.Timestamp(end)]
    if q:
        df = df[df["raw"].str.contains(q, case=False, regex=False, na=False)]
    if label == "1":
        df = df[df["label"] == 1]
    elif label == "0":
        df = df[df["label"] == 0]
    elif label == "null":
        df = df[df["label"].isna()]
    df = df.sort_values(["ts", "event_id"], kind="stable")
    return df.iloc[offset:offset + limit].reset_index(drop=True), len(df)


def events_by_ids(ds: str, ids: list[str]) -> pd.DataFrame:
    ev = published_events(ds)
    order = {e: i for i, e in enumerate(ids)}
    hit = ev[ev["event_id"].isin(order)]
    return hit.assign(_o=hit["event_id"].map(order)).sort_values("_o").drop(columns="_o").reset_index(drop=True)


def context(ds: str, event_id: str, n: int = 10) -> pd.DataFrame:
    """Published lines around an event, in time order."""
    ev = published_events(ds).reset_index(drop=True)
    pos = ev.index[ev["event_id"] == event_id]
    if not len(pos):
        return ev.iloc[0:0]
    p = int(pos[0])
    return ev.iloc[max(0, p - n):p + n + 1]


def related(ds: str, event: dict, minutes: int = 30) -> dict[str, pd.DataFrame]:
    ev = published_events(ds)
    t = pd.Timestamp(event["ts"])
    near = ev[(ev["ts"] - t).abs() <= pd.Timedelta(minutes=minutes)]
    out = {"same message type": ev[(ev["template_id"] == event["template_id"]) & (ev["event_id"] != event["event_id"])]}
    if event.get("host"):
        out[f"same host within {minutes} min"] = near[(near["host"] == event["host"]) & (near["event_id"] != event["event_id"])]
    return out


def anomalies_citing(ds: str, event_id: str) -> list[str]:
    a = anomalies(ds)
    return a.loc[a["evidence_event_ids"].map(lambda ids: event_id in ids), "anomaly_id"].tolist()


# ---------------------------------------------------------------- conversational Agent (optional)

def ask_agent(dataset: str, question: str, anomaly_id: str | None = None,
              incident_id: str | None = None) -> dict[str, Any]:
    url = advisor_url()
    if not url:
        raise AdvisorError("No conversational Agent is configured (LOGPULSE_ADVISOR_URL).")
    body = {"dataset": dataset, "question": question}
    if anomaly_id:
        body["anomaly_id"] = anomaly_id
    if incident_id:
        body["incident_id"] = incident_id
    try:
        r = requests.post(f"{url}/advisor/ask", json=body, timeout=120)
    except requests.RequestException as e:
        raise AdvisorError(f"Could not reach the Agent at {url}: {e}") from e
    if not r.ok:
        raise AdvisorError(f"The Agent returned {r.status_code}: {r.text[:300]}")
    return r.json()
