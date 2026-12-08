"""Correlation / RCA playbook: definition of done (playbooks/correlation.md).

The decisions the agent follows (grouping gap, shared context, factor weights, location share, confidence
rules) live in configs/correlation.yaml and root_cause.py; this module checks the finished output against
the playbook's definition of done, using only observable numbers.
"""
from __future__ import annotations

import json

import pandas as pd

from backend.done import check


def definition_of_done(report: dict, rca: pd.DataFrame, anoms: pd.DataFrame) -> list[dict]:
    ev, counts, inp = report.get("evaluation") or {}, report.get("counts") or {}, report.get("inputs") or {}
    out = []

    ids = [a for v in rca.get("anomaly_ids", pd.Series(dtype=str)) for a in json.loads(v)] if len(rca) else []
    dup = len(ids) - len(set(ids))
    lost = len(set(anoms["anomaly_id"].astype(str)) - set(ids)) if len(anoms) else 0
    out.append(check("every anomaly is in exactly one incident", dup == 0 and lost == 0,
                     f"{len(anoms)} anomalies, {len(rca)} incidents, {lost} not grouped, {dup} grouped twice"))

    e = report.get("evidence_check") or {}
    no_ev = int(rca["evidence_event_ids"].isin(["[]", ""]).sum()) if len(rca) else 0
    with_errors = int((rca["evidence_strength"] != "statistical").sum()) if len(rca) else 0
    out.append(check("every cited event_id exists in the events file", e.get("missing_from_events") == 0,
                     f"{e.get('cited_event_ids')} cited, {e.get('missing_from_events')} missing"))
    out.append(check("incidents with abnormal lines cite evidence", no_ev == 0 or no_ev <= len(rca) - with_errors,
                     f"{no_ev} incidents cite no event_id; {len(rca) - with_errors} are statistical-only (no WARN/ERROR lines)"))
    out.append(check("timelines built from the full events file", inp.get("events_coverage") == "full",
                     f"events coverage: {inp.get('events_coverage')} ({inp.get('events')})"))

    if not ev or not ev.get("incidents"):
        out.append(check("root cause beats chance", None, "no labelled failures to score against"))
        return out
    svc, loc = ev.get("root_cause_service") or {}, ev.get("root_cause_location") or {}
    if svc.get("scored") and svc["chance"] < 1:
        out.append(check("root-cause service beats picking a random affected service", svc["hit_rate"] > svc["chance"],
                         f"hit {svc['hit_rate']} vs chance {svc['chance']} on {svc['scored']} scored incidents"))
    else:
        out.append(check("root-cause service beats picking a random affected service", None,
                         "every scored incident had one affected service: nothing to beat" if svc.get("scored") else "no scored incident"))
    if loc.get("scored") and loc["rack_chance"] < 1:
        out.append(check("root-cause rack beats picking a random affected rack", loc["rack_hit_rate"] > loc["rack_chance"],
                         f"hit {loc['rack_hit_rate']} vs chance {loc['rack_chance']} on {loc['scored']} incidents"))
    else:
        out.append(check("root-cause rack beats picking a random affected rack", None, "no rack-level labels"))
    bc = ev.get("by_confidence") or {}
    p = [bc.get(k, {}).get("precision") for k in ("High", "Medium", "Low")]
    if all(x is not None for x in p):
        out.append(check("confidence is ordered: High more often real than Medium, Medium than Low",
                         p[0] >= p[1] >= p[2], f"precision High {p[0]} / Medium {p[1]} / Low {p[2]}"))
    else:
        out.append(check("confidence is ordered", None, f"a confidence level has no incidents: {p}"))
    return out
