"""Inputs for the Recommendation Agent, read from what Agents 1-4 wrote.

Lookup order (first file that exists and is real Parquet wins):
  anomalies     data/processed/<ds>/anomalies.parquet   -> data/published/<ds>/anomalies.parquet   (required)
  events        full events file (backend.config)        -> data/published/<ds>/events.parquet
  ground truth  data/processed/<ds>/incidents.parquet    -> data/published/<ds>/ground_truth.parquet
                (history only: recovery times + how often a diagnosis was real, always BEFORE the recommendation)
  predictions   data/processed/<ds>/predictions.parquet  (Incident Prediction Agent, schema `predictions`)
  rca           data/processed/<ds>/rca.parquet          (Correlation / RCA Agent, table `rca`)
  topology      data/metadata/topology/<ds>_topology.yaml

The events must be the SAME file Agent 1 used: evidence event_ids are line numbers of that file.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import yaml

from backend.config import OUT, ROOT, events_path

PUBLISHED = ROOT / "data" / "published"
RCA_COLS = ["rca_id", "anomaly_ids", "top_cause", "top_cause_location", "confidence", "evidence_strength",
            "suspected_dependencies"]


def is_parquet(p: Path | None) -> bool:
    """True for a real Parquet file (not a missing file or a Git LFS pointer)."""
    if p is None or not Path(p).exists():
        return False
    with open(p, "rb") as f:
        return f.read(4) == b"PAR1"


def _first(*paths) -> Path | None:
    return next((Path(p) for p in paths if is_parquet(p)), None)


def settings(dataset: str) -> dict:
    cfg = yaml.safe_load((ROOT / "configs" / "recommendation.yaml").read_text(encoding="utf-8"))
    out = dict(cfg["defaults"])
    out.update(cfg.get("datasets", {}).get(dataset, {}))
    return out


def load_anomalies(dataset: str, out: Path | None = None) -> tuple[pd.DataFrame, Path]:
    p = _first((out or OUT / dataset) / "anomalies.parquet", PUBLISHED / dataset / "anomalies.parquet")
    if p is None:
        raise FileNotFoundError(f"No anomalies for {dataset}: run `python -m backend.agents.log_analysis_agent {dataset}` first.")
    a = pd.read_parquet(p)
    a["start"], a["end"] = pd.to_datetime(a["start"]), pd.to_datetime(a["end"])
    return a.sort_values("start").reset_index(drop=True), p


def events_file(dataset: str) -> tuple[Path, str]:
    try:
        full = events_path(dataset)
    except FileNotFoundError:
        full = None
    if is_parquet(full):
        return full, "full"
    if is_parquet(PUBLISHED / dataset / "events.parquet"):
        return PUBLISHED / dataset / "events.parquet", "evidence_only"
    raise FileNotFoundError(f"No events parquet for {dataset} (full file missing or a Git LFS pointer: run `git lfs pull`).")


def load_ground_truth(dataset: str, out: Path | None = None) -> pd.DataFrame | None:
    p = _first((out or OUT / dataset) / "incidents.parquet", PUBLISHED / dataset / "ground_truth.parquet")
    return pd.read_parquet(p) if p else None


def prediction_skill(report: dict | None, min_lift: float) -> tuple[bool, str]:
    """Did the prediction agent beat chance and the 'this component often fails' base rate on held-out data?"""
    if not report or report.get("status") != "SUCCESS":
        return False, "no successful prediction_report.json: skill unknown"
    pr = (report.get("test_metrics") or {}).get("pr_auc")
    b = report.get("test_baselines") or {}
    base = max(v for v in (b.get("chance_pr_auc (= positive rate)"), b.get("component_base_rate_pr_auc"), 0.0) if v is not None)
    if pr is None:
        return False, "held-out test period has no incidents: prediction skill cannot be measured"
    if pr < min_lift * base:
        return False, f"held-out PR-AUC {pr} is not >= {min_lift} x the best baseline {base}"
    return True, f"held-out PR-AUC {pr} vs best baseline {base}"


def load_predictions(dataset: str, out: Path | None = None, mode: str = "proven",
                     min_lift: float = 1.25) -> tuple[pd.DataFrame | None, str]:
    """Predictions to use, and why. mode: proven (only if they beat the baselines) | always | never."""
    out = out or OUT / dataset
    p = _first(out / "predictions.parquet")
    if p is None:
        return None, "no predictions.parquet"
    if mode == "never":
        return None, "predictions ignored (use_predictions: never)"
    if mode == "proven":
        rp = out / "prediction_report.json"
        ok, why = prediction_skill(json.loads(rp.read_text(encoding="utf-8")) if rp.exists() else None, min_lift)
        if not ok:
            return None, f"predictions ignored: {why}"
    else:
        why = "use_predictions: always"
    df = pd.read_parquet(p)
    df["as_of"] = pd.to_datetime(df["as_of"])
    return df, f"predictions used: {why}"


def load_rca(dataset: str, out: Path | None = None) -> tuple[dict, list[str]]:
    """anomaly_id -> {rca_id, top_cause, location, confidence, evidence_strength, check}. Labels are never read
    (rca.parquet also carries f_gt_incident_ids, for the RCA Agent's own evaluation only)."""
    p = _first((out or OUT / dataset) / "rca.parquet")
    if p is None:
        return {}, []
    df = pd.read_parquet(p)
    missing = [c for c in ("rca_id", "anomaly_ids") if c not in df.columns]
    if missing:
        return {}, [f"rca.parquet ignored: missing {missing}"]
    links = {}
    for r in df.itertuples():
        info = {"rca_id": str(r.rca_id), "top_cause": getattr(r, "top_cause", "") or "",
                "location": getattr(r, "top_cause_location", None), "confidence": getattr(r, "confidence", None),
                "evidence_strength": getattr(r, "evidence_strength", None),
                "check": json.loads(getattr(r, "suspected_dependencies", None) or "[]")}
        for a in json.loads(r.anomaly_ids or "[]"):
            links[str(a)] = info
    return links, []


def load_topology(path: str | None) -> dict:
    """{'nova-compute': [hosts], 'deps:<service>': [dependencies]} from the topology YAML."""
    p = ROOT / path if path else None
    if p is None or not p.exists():
        return {}
    comps = (yaml.safe_load(p.read_text(encoding="utf-8")) or {}).get("components") or {}
    out = {}
    for name, c in comps.items():
        if isinstance(c, dict):
            if isinstance(c.get("hosts"), list):       # BGL stores a host COUNT here, OpenStack the names
                out[name] = [str(h) for h in c["hosts"]]
            out[f"deps:{name}"] = [str(d) for d in c.get("dependencies") or []]
    return out
