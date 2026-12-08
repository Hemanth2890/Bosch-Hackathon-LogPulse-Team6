"""Agent report contract (`agent-report/1`): the ONLY thing the web frontend knows about an agent.

Every agent gets an adapter in integration/reports/agents/ that turns its outputs
(data/processed/<dataset>/...) into one report. The frontend renders any report that follows this
file, so changing an agent means changing its adapter, and adding an agent means adding an adapter
and one line in integration/reports/registry.py. The frontend does not change.

Files written by `python -m integration.reports` (all under data/published/):
    index.json                          datasets, agents (in pipeline order), publish time
    <ds>/overview.json                  dataset facts + hourly activity + labelled incidents
    <ds>/agents/<agent>.json            REPORT below
    <ds>/agents/<agent>.findings.json   FINDINGS below (the agent's rows: anomalies, incidents, ...)
    <ds>/graphs.json                    optional evidence graphs, {graph id: {nodes, edges}}
    <ds>/events.json                    {event_id: log line} for every event_id a report cites

REPORT
    contract   "agent-report/1"
    id, name, order, role               who the agent is and where it sits in the pipeline
    status     ok | not_run | error | planned   not_run = no outputs yet; error = adapter failed (see `error`);
                                        planned = listed in the registry without an adapter
    dataset, ran_at, seconds
    kpis       [KPI]                    headline numbers for the agent page
    tests      [TEST]                   held-out results against a baseline: the "tested results"
    checks     [CHECK]                  integrity checks (evidence exists, split is chronological, ...)
    unit_tests {files, passed, failed, skipped, cases: [{name, outcome}]} | null
    playbook   {file, source, summary: {pass, fail, unverified}, checks: [{name, status: pass | fail | unverified,
                detail}]} | null        the agent's own definition-of-done checks (playbooks/<agent>.md)
    visuals    [VISUAL]                 charts, rendered by kind
    notes      [str]                    caveats, shown as-is
    findings   {file, count, columns: [COLUMN], id_key, title_key, evidence_key, graph_key, timeline_key,
                fields: [COLUMN]} | null

KPI      {label, value, format, hint}
TEST     {id, name, question, value, baseline, baseline_name, format, higher_is_better, n, verdict, lift, note}
         verdict: pass (clearly beats the baseline) | weak (beats it, but not by much) |
                  fail (does not beat it) | info (no baseline: reported, not judged) | missing (not reported)
CHECK    {name, status: pass | warn | fail, detail}
VISUAL   {kind: "timeseries", id, title, subtitle, points: [{t, <series keys>}], series: [{key, label, style:
              line | area | bar | step, axis: left | right, format}], markers: [{t, label, tone}],
              thresholds: [{value, label, axis}], bands: [{from, to, label}]}
         {kind: "bars", id, title, subtitle, format, rows: [{label, value, baseline, tone, note}]}
COLUMN   {key, label, type: text | mono | severity | level | pct | number | int | datetime | duration_s |
              tags | json | causes | factors | outcome | approval, width}
format   pct (0..1 shown as %) | pct100 (already %) | int | number | ratio (x) | minutes | seconds | text
"""
from __future__ import annotations

import math
from typing import Any

CONTRACT = "agent-report/1"
VERDICTS = ("pass", "weak", "fail", "info", "missing")
MIN_LIFT = 1.25          # "clearly beats": at least 25% better than the baseline ...
MIN_DELTA = 0.10         # ... or 10 points better on a 0..1 scale


def num(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else f


def verdict(value, baseline, higher_is_better: bool = True, min_lift: float = MIN_LIFT,
            min_delta: float | None = MIN_DELTA) -> tuple[str, float | None]:
    """Judge a held-out result against its baseline. Returns (verdict, lift)."""
    v, b = num(value), num(baseline)
    if v is None:
        return "missing", None
    if b is None:
        return "info", None
    # lift = how many times better than the baseline (>1 is better), in the metric's own direction
    if higher_is_better:
        lift = v / b if b > 0 else None
        gain = v - b
    else:
        lift = b / v if v > 0 else None
        gain = b - v
    lift = round(lift, 3) if lift is not None else None
    if gain <= 0:
        return "fail", lift
    clearly = (lift is not None and lift >= min_lift) or (min_delta is not None and gain >= min_delta - 1e-9)
    return ("pass" if clearly else "weak"), lift


def test(id: str, name: str, question: str, value, baseline=None, baseline_name: str | None = None,
         fmt: str = "pct", higher_is_better: bool = True, n=None, note: str | None = None,
         min_lift: float = MIN_LIFT, min_delta: float | None | str = "auto") -> dict:
    if min_delta == "auto":                      # a 10-point gain only means something on a 0..1 scale
        min_delta = MIN_DELTA if fmt == "pct" else None
    v, lift = verdict(value, baseline, higher_is_better, min_lift, min_delta)
    return {"id": id, "name": name, "question": question, "value": num(value), "baseline": num(baseline),
            "baseline_name": baseline_name, "format": fmt, "higher_is_better": higher_is_better,
            "n": None if n is None else int(n), "verdict": v, "lift": lift, "note": note}


def check(name: str, ok: bool | None, detail: str = "", warn_only: bool = False) -> dict:
    status = "pass" if ok else ("warn" if (warn_only or ok is None) else "fail")
    return {"name": name, "status": status, "detail": detail}


def kpi(label: str, value, fmt: str = "int", hint: str | None = None) -> dict:
    return {"label": label, "value": value if isinstance(value, str) else num(value), "format": fmt, "hint": hint}


def col(key: str, label: str, type_: str = "text", width: int | None = None) -> dict:
    return {"key": key, "label": label, "type": type_, "width": width}


def empty_report(meta: dict, dataset: str, status: str = "not_run", error: str | None = None) -> dict:
    return {"contract": CONTRACT, **meta, "dataset": dataset, "status": status, "error": error,
            "ran_at": None, "seconds": None, "kpis": [], "tests": [], "checks": [], "unit_tests": None,
            "visuals": [], "notes": [], "findings": None, "playbook": None}


def validate(report: dict) -> list[str]:
    """Problems that would break the frontend. Empty list = fine."""
    p = []
    for k in ("contract", "id", "name", "order", "status", "kpis", "tests", "checks", "visuals", "notes"):
        if k not in report:
            p.append(f"missing key '{k}'")
    for t in report.get("tests", []):
        if t.get("verdict") not in VERDICTS:
            p.append(f"test {t.get('id')}: bad verdict {t.get('verdict')}")
    for v in report.get("visuals", []):
        if v.get("kind") not in ("timeseries", "bars"):
            p.append(f"visual {v.get('id')}: unknown kind {v.get('kind')}")
    f = report.get("findings")
    if f and not f.get("columns"):
        p.append("findings without columns")
    return p


def summarize_tests(tests: list[dict]) -> dict[str, Any]:
    out = {k: 0 for k in VERDICTS}
    for t in tests:
        out[t["verdict"]] += 1
    return out
