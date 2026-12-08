"""Publish the Day 2 agents' outputs for the dashboard: root causes, risk forecast, recommended actions.

    python -m integration.publish_agents                 (both datasets)
    python -m integration.publish_agents bgl

Run after the agents (correlation, prediction, recommendation) and after `integration.publish`, which
rewrites events.parquet. `integration.publish` calls this at its end, so one command refreshes everything.

Reads data/processed/<ds>/ and writes to data/published/<ds>/ (see AGENT_FILES in integration/contract.py):
    rca.parquet              schema `rca`, without label columns (f_*)
    predictions.parquet      schema `predictions`, Medium and High rows only (Low rows are most of BGL's 420k)
    recommendations.parquet  schema `recommendations`
    agents.json              each agent's status, evaluation and definition-of-done checks
and adds the log lines these outputs cite to events.parquet (is_evidence stays False: that flag marks the
Log Analysis Agent's own evidence), so every cited event_id can be opened in the dashboard.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from integration.contract import AGENT_FILES, CONTRACT_VERSION  # noqa: E402

PUBLISHED = ROOT / "data" / "published"
PROCESSED = ROOT / "data" / "processed"
REPORTS = {"correlation": "rca_report.json", "prediction": "prediction_report.json",
           "recommendation": "recommendation_report.json"}
KEEP = {
    "correlation": ["inputs", "counts", "evidence_check", "evaluation", "definition_of_done"],
    "prediction": ["status", "reason", "horizon_minutes", "incidents", "positive_rate", "threshold", "medium_threshold",
                   "split", "test_metrics", "test_baselines", "time_to_failure", "predictions_written",
                   "predictions_by_level", "note", "definition_of_done"],
    "recommendation": ["inputs", "counts", "split", "evidence_check", "evaluation", "definition_of_done"],
}


def _ids(v) -> list[str]:
    return json.loads(v) if isinstance(v, str) and v else []


def cited_ids(rca: pd.DataFrame | None, rec: pd.DataFrame | None, pred: pd.DataFrame | None) -> set[str]:
    ids: set[str] = set()
    if rca is not None:
        for r in rca.itertuples():
            ids.update(_ids(r.evidence_event_ids))
            ids.update(e["event_id"] for e in json.loads(r.timeline) if e.get("event_id"))
            for c in json.loads(r.root_causes):
                ids.update(c.get("evidence_event_ids", []))
    for t in (rec, pred):
        if t is not None:
            for v in t["evidence_event_ids"].dropna():
                ids.update(_ids(v))
    return ids


def _events_file(ds: str) -> Path:
    from backend.recommendation.inputs import events_file
    path, coverage = events_file(ds)
    if coverage != "full":
        raise FileNotFoundError(f"the full events file for {ds} is needed to publish the lines the agents cite")
    return Path(path)


def add_evidence_lines(ds: str, out: Path, ids: set[str]) -> int:
    """Append the cited lines that are not published yet. Returns how many were added."""
    ev = pd.read_parquet(out / "events.parquet")
    missing = ids - set(ev["event_id"])
    if not missing:
        return 0
    cols = [c for c in ev.columns if c != "is_evidence"]
    new = pd.read_parquet(_events_file(ds), columns=cols, filters=[("event_id", "in", sorted(missing))])
    still = missing - set(new["event_id"])
    if still:
        raise ValueError(f"{len(still)} cited event ids are not in the events file, e.g. {sorted(still)[:3]}")
    new["is_evidence"] = False
    for c in cols:                      # keep the published dtypes (concat would otherwise widen them)
        if str(ev[c].dtype) != str(new[c].dtype):
            try:
                new[c] = new[c].astype(ev[c].dtype)
            except (TypeError, ValueError):
                pass
    ev = pd.concat([ev, new[ev.columns]], ignore_index=True).sort_values(["ts", "event_id"], kind="stable")
    ev.to_parquet(out / "events.parquet", index=False, compression="zstd")
    return len(new)


def publish_agents(ds: str, processed: Path | None = None, out: Path | None = None) -> dict:
    processed, out = processed or PROCESSED / ds, out or PUBLISHED / ds
    if not (out / "manifest.json").exists():
        raise FileNotFoundError(f"publish the Log Analysis output first: python -m integration.publish {ds}")
    tables = {}
    for name in AGENT_FILES:
        if not name.endswith(".parquet"):
            continue
        src = processed / name
        if not src.exists():
            (out / name).unlink(missing_ok=True)       # never leave an older run's table behind
            tables[name] = None
            continue
        df = pd.read_parquet(src)
        df = df[[c for c in df.columns if not c.startswith("f_")]]          # no label columns on the dashboard
        if name == "predictions.parquet":
            df = df[df["risk_level"].isin(["Medium", "High"])]
        df.to_parquet(out / name, index=False, compression="zstd")
        tables[name] = df
    reports = {}
    for agent, file in REPORTS.items():
        p = processed / file
        if p.exists():
            r = json.loads(p.read_text(encoding="utf-8"))
            reports[agent] = {k: r[k] for k in KEEP[agent] if k in r}
    text = json.dumps(reports, indent=2, default=str)
    for local in {str(ROOT), str(ROOT.resolve())}:                       # never publish a local user folder
        text = text.replace(json.dumps(local + "\\")[1:-1], "").replace(json.dumps(local)[1:-1], ".")
    (out / "agents.json").write_text(text, encoding="utf-8")
    added = add_evidence_lines(ds, out, cited_ids(tables["rca.parquet"], tables["recommendations.parquet"],
                                                  tables["predictions.parquet"]))
    m = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    m["contract_version"] = CONTRACT_VERSION
    m["agents"] = {"rca": 0 if tables["rca.parquet"] is None else len(tables["rca.parquet"]),
                   "predictions_medium_high": 0 if tables["predictions.parquet"] is None else len(tables["predictions.parquet"]),
                   "recommendations": 0 if tables["recommendations.parquet"] is None else len(tables["recommendations.parquet"]),
                   "reports": sorted(reports), "evidence_lines_added": added}
    (out / "manifest.json").write_text(json.dumps(m, indent=2, default=str), encoding="utf-8")
    return m["agents"]


if __name__ == "__main__":
    for d in sys.argv[1:] or ["openstack", "bgl"]:
        print(d, publish_agents(d))
