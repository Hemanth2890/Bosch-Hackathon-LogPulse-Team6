"""Adapter: the team's Log Analysis Agent (backend/agents/log_analysis_agent.py) -> AgentRun.

This is the ONLY file that knows how that Agent works. To use a changed or different Agent,
edit this file or add a sibling adapter and register it in integration/adapters/__init__.py.
The dashboard does not change.

How results are read without modifying the Agent: `LogAnalysisAgent.analyze()` hands its
window table and anomaly list to `insights.summarize()`. We wrap that one call to keep the
arguments, then call the original, so the Agent's logic and files are untouched.
If the Agent ever returns or writes these objects itself, read them directly instead.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

from integration.contract import AgentRun

ROOT = Path(__file__).resolve().parents[2]
NAME = "Log Analysis Agent (backend.agents.log_analysis_agent)"


def run(dataset: str) -> AgentRun:
    sys.path.insert(0, str(ROOT))
    from backend.agents import log_analysis_agent as agent_mod
    from backend.config import settings

    captured: dict = {}
    original = agent_mod.insights.summarize

    def capture(ds, events_file, df, win, incs, signals, evaluation, gt, out_dir, window):
        captured.update(df=df, win=win, incs=incs, gt=gt, events_file=events_file, window=window)
        return original(ds, events_file, df, win, incs, signals, evaluation, gt, out_dir, window)

    agent_mod.insights.summarize = capture
    try:
        raw = agent_mod.LogAnalysisAgent().analyze(dataset)
    finally:
        agent_mod.insights.summarize = original

    s = settings(dataset)
    gt = captured["gt"] if captured["gt"] is not None and len(captured["gt"]) else None
    return AgentRun(
        dataset=dataset, agent=NAME,
        summary=_summary(raw, s),
        anomalies=_anomalies(captured["incs"], dataset),
        windows=captured["win"],
        events_file=str(captured["events_file"]),
        event_order=captured["df"]["event_id"].astype(str),
        ground_truth=gt, raw_summary=raw, settings=s,
    )


def _summary(raw: dict, s: dict) -> dict:
    o, d, ev = raw["overview"], raw["detection"], raw.get("evaluation", {})
    evaluation = {"available": bool(ev.get("ground_truth"))}
    for k in ("incident_level", "incident_level_high", "entity_level"):
        if k in ev:
            evaluation[k] = ev[k]
    sig = raw.get("early_signals", {})
    return {
        "dataset": raw["dataset"], "window": raw["window"],
        "lookback_s": pd.Timedelta(s["window"]).total_seconds() * int(s["lookback_windows"]),
        "events_total": o["events"], "start": o["start"], "end": o["end"], "n_templates": o["templates"],
        "detection": {"windows": d["windows"], "anomalies": d["anomalies"],
                      "ground_truth_incidents": d["ground_truth_incidents"]},
        "evaluation": evaluation,
        "most_affected": {k: list(v) for k, v in raw.get("most_affected", {}).items()},
        "early_signals": {"source": sig.get("onset_source"), "lookback": sig.get("lookback"),
                          "onsets": sig.get("onsets"),
                          "metric_precursors": sig.get("metric_precursors", []),
                          "template_precursors": sig.get("template_precursors", [])},
    }


def _anomalies(incs: list[dict], dataset: str) -> pd.DataFrame:
    rows = [{
        "anomaly_id": i["anomaly_id"], "dataset": dataset, "kind": i["kind"],
        "scope": i["scope"], "scope_value": str(i["scope_value"]),
        "start": pd.Timestamp(i["start"]), "end": pd.Timestamp(i["end"]),
        "detector": i["detector"], "signal": i["signal"], "score_raw": float(i["score"]),
        "severity": i["severity"], "points": int(i["points"]),
        "severity_breakdown": json.dumps(i["breakdown"]), "reasons": json.dumps(i["reasons"]),
        "is_transient": i["features"].get("windows", 1) <= 1,
        "features": json.dumps(i["features"], default=float),
        "services": json.dumps(i["top_services"]), "hosts": json.dumps(i["top_hosts"]),
        "racks": json.dumps(i["top_racks"]), "evidence_event_ids": json.dumps(i["evidence_event_ids"]),
        "explanation": (i["reasons"][0] if i["reasons"] else i["signal"])[:300],
    } for i in incs]
    a = pd.DataFrame(rows)
    a["score_pct"] = a["score_raw"].rank(pct=True).round(4) if len(a) else []
    return a
