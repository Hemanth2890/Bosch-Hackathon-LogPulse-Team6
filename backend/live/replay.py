"""Live replay: play a slice of the recorded logs back and run the real pipeline on it, through the orchestrator.

BGL and OpenStack are recorded datasets, so "live" means a replay of real logs, said plainly on screen. For one
time window the orchestrator runs every agent's real code on just that slice:

    replay  -> log_analysis -> correlation -> prediction -> recommendation -> evidence

- log_analysis: the real agent on the window plus the CONTEXT before it (its detectors need a normal to
  compare with; the Isolation Forest learns it from that day).
- correlation: the real agent. Its history factor sees labelled failures that ended before each incident,
  exactly as in the full run (past-only), so no answer leaks in.
- prediction: scoring mode. The model the full run trained is applied as-is, never retrained on the window.
- recommendation: the real agent, with the rule precision the full run learned on its training period.
- evidence: the orchestrator combines the agents' outputs into one evidence bundle per incident
  (backend/orchestration/evidence.py), with the explanation heatmaps.

Each run gets its own folder data/live/<run_id>/ (events.parquet = the slice, <ds>/ = agent outputs). It runs in
its own process, started by the API, with LOGPULSE_OUT / LOGPULSE_EVENTS pointing the agents there:

    python -m backend.live.replay data/live/<run_id>
"""
from __future__ import annotations

import json
import os
import sys
import time
import traceback
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
LIVE = ROOT / "data" / "live"
FULL = ROOT / "data" / "processed"
EVENT_FILES = {"bgl": "events_bgl.parquet", "openstack": "events.parquet"}
CONTEXT = {"bgl": "24h", "openstack": "12h"}

# Incidents from each dataset's held-out TEST period (the prediction model never saw them), chosen because all
# four agents have something to show. The window is what the audience sees; the context before it is not shown.
PRESETS = {
    "bgl": [
        {"id": "bgl-memory", "title": "Kernel crash on a compute card", "incident": "BGL-C1197",
         "start": "2005-12-05 20:00", "end": "2005-12-05 22:00",
         "story": "Correctable memory errors pile up, then a machine-check interrupt crashes a compute card."},
        {"id": "bgl-r63", "title": "Midplane R63 failure", "incident": "BGL-C1132",
         "start": "2005-11-28 17:00", "end": "2005-11-28 19:00",
         "story": "A burst of fatal kernel errors concentrated on one midplane."},
    ],
    "openstack": [
        {"id": "os-slowvm", "title": "Slow VM creation on one host", "incident": "OPENSTACK-C0002",
         "start": "2017-05-14 21:00", "end": "2017-05-14 22:15",
         "story": "VMs on one compute host take 2-3x longer to spawn than normal."},
    ],
}


def events_file(ds: str) -> Path:
    for base in (ROOT, ROOT.parent):
        p = base / EVENT_FILES.get(ds, f"events_{ds}.parquet")
        if p.is_file():
            return p
    raise FileNotFoundError(f"no events file for {ds}")


def new_run(ds: str, start: str, end: str, preset: str | None = None) -> Path:
    s, e = pd.Timestamp(start), pd.Timestamp(end)
    if not (pd.Timedelta("10min") <= e - s <= pd.Timedelta("6h")):
        raise ValueError("the window must be between 10 minutes and 6 hours long")
    rid = f"{ds}-{datetime.now(timezone.utc):%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:4]}"
    d = LIVE / rid
    d.mkdir(parents=True)
    meta = {"run_id": rid, "dataset": ds, "start": str(s), "end": str(e), "preset": preset,
            "context_start": str(s - pd.Timedelta(CONTEXT.get(ds, "24h"))), "created_at": _now()}
    (d / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    _progress(d, stage="queued")
    return d


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _progress(d: Path, **kv) -> None:
    p = d / "progress.json"
    cur = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"log": []}
    cur.update(kv)
    if "stage" in kv:
        cur["log"].append({"at": _now(), "stage": kv["stage"]})
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(cur, indent=1, default=str), encoding="utf-8")
    tmp.replace(p)


def slice_events(ds: str, d: Path, meta: dict) -> dict:
    import pyarrow.parquet as pq
    t = pq.read_table(events_file(ds), filters=[("ts", ">=", pd.Timestamp(meta["context_start"])),
                                                ("ts", "<", pd.Timestamp(meta["end"]))])
    pq.write_table(t, d / "events.parquet")
    ts = t.column("ts").to_pandas()
    shown = int((ts >= pd.Timestamp(meta["start"])).sum())
    return {"lines_in_window": shown, "lines_with_context": t.num_rows}


# ------------------------------------------------------------------ the steps, as orchestrator runners
def runners(d: Path, meta: dict) -> dict:
    ds = meta["dataset"]
    end = pd.Timestamp(meta["end"])

    def mark(step):
        _progress(d, stage=step)

    def log_analysis(_ds, mem):
        mark("log_analysis")
        from backend.agents.log_analysis_agent import LogAnalysisAgent
        s = LogAnalysisAgent().analyze(ds)
        # labelled failures up to the window's end, for correlation's past-only history and for checking;
        # the agents never see a failure before it has happened (History settles it after it ends)
        full = FULL / ds / "incidents.parquet"
        if full.exists():
            gt = pd.read_parquet(full)
            gt[pd.to_datetime(gt["start"]) <= end].to_parquet(d / ds / "incidents.parquet")
        a = pd.read_parquet(d / ds / "anomalies.parquet") if (d / ds / "anomalies.parquet").exists() else pd.DataFrame()
        shown = a[pd.to_datetime(a["start"]) >= pd.Timestamp(meta["start"])] if len(a) else a
        return {"headline": f"{len(shown)} anomal{'y' if len(shown) == 1 else 'ies'} in the window"
                            + (f" ({(shown['severity'] == 'High').sum()} High)" if len(shown) else ""),
                "definition_of_done": s["definition_of_done"]["summary"]}

    def correlation(_ds, mem):
        mark("correlation")
        from backend.agents.correlation_agent import CorrelationAgent
        # the full run's incidents that ended before this slice starts are history the agent would already know
        seed = []
        full = FULL / ds / "rca.parquet"
        if full.exists():
            old = pd.read_parquet(full, columns=["start", "end", "root_causes"])
            old = old[pd.to_datetime(old["end"]) < pd.Timestamp(meta["context_start"])]
            seed = [{"start": pd.Timestamp(r.start), "end": pd.Timestamp(r.end),
                     "root_causes": json.loads(r.root_causes) if isinstance(r.root_causes, str) else list(r.root_causes)}
                    for r in old.itertuples()]
        r = CorrelationAgent().analyze(ds, history_seed=seed)
        inc = pd.read_parquet(d / ds / "rca.parquet")
        inc = inc[pd.to_datetime(inc["end"]) >= pd.Timestamp(meta["start"])]
        top = inc.assign(_c=inc["confidence"].map({"High": 0, "Medium": 1, "Low": 2})).sort_values(["_c", "top_score"],
                                                                                                    ascending=[True, False])
        h = f"{len(inc)} incident{'s' if len(inc) != 1 else ''}"
        if len(top):
            t = top.iloc[0]
            h += f"; root cause {t['top_cause']} at {t['top_cause_location']} ({t['confidence']})"
        return {"headline": h, "counts": r.get("counts")}

    def prediction(_ds, mem):
        mark("prediction")
        from backend.prediction.schema_adapter import score
        r = score(ds, d / ds, FULL / ds, since=pd.Timestamp(meta["start"]) - pd.Timedelta("30min"))
        if r.get("status") != "SUCCESS":
            return {"headline": r.get("reason", "not available"), "status": r.get("status")}
        lv = r.get("predictions_by_level", {})
        return {"headline": f"{lv.get('High', 0)} High and {lv.get('Medium', 0)} Medium risk scores",
                "model": "trained in the full run, not retrained"}

    def recommendation(_ds, mem):
        mark("recommendation")
        from backend.agents.recommendation_agent import RecommendationAgent
        full = FULL / ds / "recommendation_report.json"
        prior = json.loads(full.read_text(encoding="utf-8")).get("rule_precision") if full.exists() else None
        r = RecommendationAgent().analyze(ds, prior_precision=prior)
        rec = pd.read_parquet(d / ds / "recommendations.parquet")
        rec = rec[pd.to_datetime(rec["as_of"]) >= pd.Timestamp(meta["start"])]
        first = rec[rec["rank"] == 1]
        return {"headline": f"{len(rec)} actions; {(first['priority'] == 'High').sum()} High-priority first actions",
                "counts": r.get("counts", {}).get("first_action_by_priority")}

    def evidence(_ds, mem):
        mark("context")
        from backend.orchestration.evidence import Plan, Source, explain, agent_proof
        src = Source.replay(d, ds)
        inc = src.incidents
        if len(inc):
            inc = inc[pd.to_datetime(inc["end"]) >= pd.Timestamp(meta["start"])]
        result = {"proof": agent_proof(ds), "incidents": [], "main": None}
        if len(inc):
            order = inc.assign(_c=inc["confidence"].map({"High": 0, "Medium": 1, "Low": 2}),
                               _s=inc["severity"].map({"High": 0, "Medium": 1, "Low": 2}))
            order = order.sort_values(["_s", "_c", "top_score"], ascending=[True, True, False])
            result["incidents"] = [{"id": r.rca_id, "start": str(r.start), "severity": r.severity,
                                    "confidence": r.confidence, "root_cause": r.top_cause, "where": r.top_cause_location}
                                   for r in order.itertuples()]
            result["main"] = explain(src, order.iloc[0])
        result["window"] = window_view(src, meta)
        text = json.dumps(result, indent=1, default=str)
        (d / "result.json").write_text(text, encoding="utf-8")
        # the evidence bundle IS this run's LLM context: the Advisor words answers from it
        (d / ds / "llm_context.json").write_text(text, encoding="utf-8")
        chain = (result["main"] or {}).get("reason_chain", [])
        (d / ds / "llm_context.md").write_text("\n".join(f"- {c['agent']}: {c['text']}" for c in chain), encoding="utf-8")
        return {"headline": f"evidence combined for {len(result['incidents'])} incident(s)"}

    def headed(sid, fn):
        """Keep each step's one-line headline for the dashboard (the audit trail has statuses, not headlines)."""
        def run(_ds, mem):
            out = fn(_ds, mem)
            p = d / "headlines.json"
            h = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
            h[sid] = out.get("headline")
            p.write_text(json.dumps(h), encoding="utf-8")
            return out
        return run

    return {sid: headed(sid, fn) for sid, fn in (("log_analysis", log_analysis), ("correlation", correlation),
                                                 ("prediction", prediction), ("recommendation", recommendation),
                                                 ("context", evidence))}


def window_view(src, meta: dict) -> dict:
    """What the dashboard shows for the window: event counts per 5 min, anomalies, risk, actions."""
    s, e = pd.Timestamp(meta["start"]), pd.Timestamp(meta["end"])
    ev = src.events_between(s, e, ("ts", "severity"))
    bins = pd.date_range(s, e, freq="5min", inclusive="left")
    b = pd.to_datetime(ev["ts"]).dt.floor("5min")
    per = pd.DataFrame({"bin": b, "err": ev["severity"] >= 2}).groupby("bin").agg(n=("err", "size"), errors=("err", "sum"))
    per = per.reindex(bins, fill_value=0)
    a = src.anomalies
    a = a[(pd.to_datetime(a["end"]) >= s) & (pd.to_datetime(a["start"]) < e)] if len(a) else a
    p = src.predictions
    risk = []
    if len(p):
        p = p[(p["as_of"] >= s) & (p["as_of"] < e)]
        top = p.groupby("as_of")["risk_score"].max()
        risk = [{"t": str(t), "risk": round(float(v), 3)} for t, v in top.items()]
    r = src.recommendations
    if len(r):
        r = r[(pd.to_datetime(r["as_of"]) >= s) & (pd.to_datetime(r["as_of"]) < e + pd.Timedelta("30min"))]
    thr = {}
    full = FULL / src.ds / "prediction_report.json"
    if full.exists():
        fr = json.loads(full.read_text(encoding="utf-8"))
        thr = {"High": fr.get("threshold"), "Medium": fr.get("medium_threshold")}
    return {"activity": [{"t": str(t), "lines": int(x.n), "errors": int(x.errors)} for t, x in per.iterrows()],
            "anomalies": [{"id": x.anomaly_id, "start": str(x.start), "end": str(x.end), "severity": x.severity,
                           "signal": x.signal, "explanation": x.explanation} for x in a.sort_values("start").itertuples()] if len(a) else [],
            "risk": risk, "risk_thresholds": thr,
            "actions": [{"id": x.rec_id, "priority": x.priority, "action": x.action, "incident": x.incident_id,
                         "approval_required": bool(x.approval_required)}
                        for x in r.assign(_p=r["priority"].map({"High": 0, "Medium": 1, "Low": 2}))
                                  .sort_values(["_p", "rank"]).drop_duplicates("action").head(8).itertuples()] if len(r) else []}


def main(run_dir: str) -> int:
    d = Path(run_dir).resolve()
    meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    ds = meta["dataset"]
    os.environ["LOGPULSE_OUT"], os.environ["LOGPULSE_EVENTS"] = str(d), str(d / "events.parquet")
    t0 = time.time()
    try:
        _progress(d, stage="replay", status="running", started_at=_now())
        sl = slice_events(ds, d, meta)
        _progress(d, replay={**sl, "seconds": round(time.time() - t0, 1)})
        from backend.orchestration.orchestrator import Orchestrator      # after the env vars: agents read them on import
        orch = Orchestrator(publish=False, runners=runners(d, meta), out_dir=d, retry_pause_s=0.5)
        audit = orch.run(ds)
        _progress(d, stage="done", status=audit["status"], seconds=round(time.time() - t0, 1), finished_at=_now())
        return 0
    except Exception as e:  # noqa: BLE001  shown on the dashboard as the run's error
        _progress(d, stage="error", status="failed", error=f"{type(e).__name__}: {e}",
                  trace=traceback.format_exc()[-2000:], finished_at=_now())
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
