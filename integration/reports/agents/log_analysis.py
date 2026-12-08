"""Log Analysis Agent (backend/agents/log_analysis_agent.py) -> agent report.

Reads data/processed/<ds>/: summary.json, anomalies.parquet, windows.parquet, early_warnings.json.
"""
from __future__ import annotations

import pandas as pd

from integration.reports.common import SEV_ORDER, Ctx, as_list, hourly, iso, pick_freq
from integration.reports.contract import check, col, kpi, test

OUTPUTS = ("summary.json", "anomalies.parquet")


def build(ctx: Ctx) -> dict:
    s = ctx.json("summary.json", {})
    det, ov, ev = s.get("detection", {}), s.get("overview", {}), s.get("evaluation", {}) or {}
    inc, high = ev.get("incident_level", {}) or {}, ev.get("incident_level_high", {}) or {}
    win = (ev.get("window_level", {}) or {}).get("incident_gate", {}) or {}
    ent = ev.get("entity_level", {}) or {}
    a = ctx.table("anomalies.parquet")

    kpis = [
        kpi("Log lines analysed", ov.get("events")),
        kpi("5-min windows", det.get("windows")),
        kpi("Anomalies", det.get("anomalies"), hint="after the gate and merging"),
        kpi("High severity", (det.get("by_severity") or {}).get("High")),
        kpi("Labelled failures", det.get("ground_truth_incidents"), hint="ground truth, used only for scoring"),
    ]

    tests = []
    if inc:
        tests += [
            test("detected", "Failures detected", "What share of labelled failures does an anomaly overlap?",
                 inc.get("detected_pct"), None, fmt="pct100", n=inc.get("ground_truth")),
            test("early_all", "Early warning, any alert",
                 "Does an alert come before a failure more often than at a random failure-free moment?",
                 inc.get("early_pct"), inc.get("early_chance_pct"), "random moment (chance)", "pct100",
                 n=inc.get("ground_truth")),
        ]
    if high:
        tests.append(test("early_high", "Early warning, High alerts",
                          "Do High-severity alerts come before failures more often than chance?",
                          high.get("early_pct"), high.get("early_chance_pct"), "random moment (chance)", "pct100",
                          n=high.get("ground_truth")))
        tests.append(test("high_precision", "High alerts that are real",
                          "Of the High-severity anomalies, how many overlap a labelled failure?",
                          high.get("precision"), None, fmt="pct", n=high.get("incidents")))
    if win.get("flagged"):
        base = (win.get("positives") or 0) / det["windows"] if det.get("windows") else None
        tests.append(test("window_precision", "Flagged windows that are real",
                          "Of the windows the gate flags, how many contain a labelled failure?",
                          win.get("precision"), base, "random window", "pct", n=win.get("flagged")))
    if ent:
        tests.append(test("entity_f1", "Faulty VMs found (F1)", "Are the labelled faulty VMs the ones flagged?",
                          ent.get("f1"), None, fmt="pct", n=ent.get("positives"),
                          note=f"precision {ent.get('precision')}, recall {ent.get('recall')}"))
    if inc:
        tests.append(test("false_alarms", "False alarms per day", "How many anomalies overlap no labelled failure, per day?",
                          inc.get("false_alarms_per_day"), None, fmt="number", higher_is_better=False))

    checks = []
    if a is not None:
        no_ev = int(a["evidence_event_ids"].map(lambda v: len(as_list(v)) == 0).sum())
        checks.append(check("Every anomaly cites log lines", no_ev == 0,
                            f"{no_ev} of {len(a)} anomalies cite no event_id" if no_ev else f"all {len(a)} cite event_ids"))

    visuals = []
    w = ctx.table("windows.parquet", ["scope", "window_start", "n_events", "n_error", "n_warn"])
    if w is not None and len(w):
        allw = w[w["scope"] == "all"]
        freq = pick_freq(allw["window_start"].min(), allw["window_start"].max())
        h = hourly(allw, freq)
        markers = []
        if a is not None:
            for r in a[a["severity"] == "High"].sort_values("start").itertuples():
                markers.append({"t": iso(r.start), "label": f"{r.anomaly_id}: {r.signal}", "tone": "high"})
        visuals.append({"kind": "timeseries", "id": "activity", "title": "Activity and High anomalies",
                        "subtitle": f"Log lines and error lines per {freq}; markers are High-severity anomalies",
                        "points": h[["t", "events", "errors"]].to_dict(orient="records"),
                        "series": [{"key": "events", "label": "Log lines", "style": "area", "axis": "left", "format": "int"},
                                   {"key": "errors", "label": "Error lines", "style": "line", "axis": "right", "format": "int"}],
                        "markers": markers[:400], "thresholds": [], "bands": []})
    pbs = ev.get("precision_by_severity") or {}
    if pbs:
        visuals.append({"kind": "bars", "id": "precision_by_severity", "title": "Precision by severity",
                        "subtitle": "Share of anomalies of each severity that overlap a labelled failure",
                        "format": "pct", "rows": [{"label": k, "value": pbs[k], "tone": k.lower()}
                                                  for k in ("High", "Medium", "Low") if k in pbs]})
    if inc.get("early_pct") is not None:
        rows = [{"label": "Any alert", "value": inc.get("early_pct"), "baseline": inc.get("early_chance_pct")}]
        if high:
            rows.append({"label": "High alerts", "value": high.get("early_pct"), "baseline": high.get("early_chance_pct")})
        visuals.append({"kind": "bars", "id": "early_vs_chance", "title": "Early warning vs chance",
                        "subtitle": "% of failures with an alert before them; the tick is the chance rate",
                        "format": "pct100", "rows": rows})

    findings, rows = None, []
    if a is not None:
        a = a.assign(_r=a["severity"].map(SEV_ORDER)).sort_values(["_r", "start"], ascending=[True, False])
        for r in a.itertuples():
            rows.append({
                "id": r.anomaly_id, "severity": r.severity, "start": iso(r.start), "end": iso(r.end),
                "scope": f"{r.scope}: {r.scope_value}" if r.scope != "all" else "whole system",
                "signal": r.signal, "detector": r.detector, "score": round(float(r.score), 2),
                "explanation": r.explanation,
                "early_warning_for": as_list(getattr(r, "f_early_warning_for", None)),
                "evidence": ctx.cite(r.evidence_event_ids)})
        findings = {"title": "Anomalies", "count": len(rows), "id_key": "id", "title_key": "explanation",
                    "evidence_key": "evidence",
                    "columns": [col("id", "Anomaly", "mono", 130), col("severity", "Severity", "severity", 96),
                                col("start", "Start", "datetime", 150), col("scope", "Where", "text", 160),
                                col("signal", "Signal", "mono", 130), col("explanation", "What happened", "text")],
                    "fields": [col("detector", "Detectors", "mono"), col("score", "Score", "number"),
                               col("end", "End", "datetime"), col("early_warning_for", "Came before", "tags")],
                    "rows": rows}

    notes = []
    if inc and inc.get("early_pct") is not None and inc.get("early_pct", 0) <= (inc.get("early_chance_pct") or 0) * 1.25:
        notes.append("Alerts in general barely beat chance as early warnings: this agent detects failures as they "
                     "happen. Prediction is the Prediction Agent's job.")
    return {"seconds": None, "ran_at": ctx.mtime(*OUTPUTS), "kpis": kpis, "tests": tests, "checks": checks,
            "visuals": visuals, "notes": notes, "findings": findings}
