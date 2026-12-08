"""Log Analysis playbook: definition of done (playbooks/log_analysis.md).

The rules the agent follows (windows, detectors, false-alarm gate, severity points, early-signal chance check)
live in configs/analysis.yaml and backend/detection/. This module checks the finished output against the
playbook's definition of done, using only observable numbers. Labels are read here only to score.
"""
from __future__ import annotations

import json

import pandas as pd

from backend.done import check

MIN_DETECTED_PCT = 80.0          # share of labelled failures an anomaly must overlap
MAX_HIGH_FALSE_ALARMS_PER_DAY = 1.0


def _ids(v) -> list[str]:
    try:
        return json.loads(v) if isinstance(v, str) and v else []
    except ValueError:
        return []


def definition_of_done(summary: dict, anomalies: pd.DataFrame, event_ids: pd.Series, windows: pd.DataFrame,
                       min_coverage: float) -> list[dict]:
    out = []
    n = len(anomalies)
    cited = [i for v in anomalies.get("evidence_event_ids", pd.Series(dtype=str)) for i in _ids(v)] if n else []
    no_ev = sum(1 for v in anomalies.get("evidence_event_ids", pd.Series(dtype=str)) if not _ids(v)) if n else 0
    missing = len(set(cited) - set(event_ids[event_ids.isin(set(cited))].astype(str))) if cited else 0
    out.append(check("every anomaly cites real log lines (event_ids that exist in the events file)",
                     n == 0 or (no_ev == 0 and missing == 0),
                     f"{n} anomalies, {no_ev} without evidence, {len(set(cited))} cited, {missing} missing"))
    bad_sev = int((~anomalies["severity"].isin(["Low", "Medium", "High"])).sum()) if n else 0
    no_expl = int(anomalies["explanation"].fillna("").astype(str).str.len().eq(0).sum()) if n else 0
    out.append(check("every anomaly has a severity (High / Medium / Low) and an explanation",
                     bad_sev == 0 and no_expl == 0, f"{bad_sev} without a valid severity, {no_expl} without an explanation"))

    # no file-edge alerts: windows less than `min_coverage` inside the log cannot fire on volume / rate / latency
    edge = 0
    if n and "f_coverage" in windows:
        allw = windows[windows["scope"] == "all"]
        vol = anomalies[anomalies["signal"].astype(str).str.contains("volume|n_events|rate|latency", regex=True)]
        for a in vol.itertuples():
            cover = allw.loc[(allw["window_start"] < a.end) & (allw["window_end"] > a.start), "f_coverage"]
            edge += int(len(cover) > 0 and bool((cover < min_coverage).all()))
    out.append(check("no volume / rate / latency anomaly comes from a half-empty file-edge window alone", edge == 0,
                     f"{edge} such anomalies (min coverage {min_coverage})"))

    ew = (summary.get("early_signals") or {}).get("early_warnings") or {}
    beats = (ew.get("precursor_vs_chance") or 0) >= 1.25
    honest = beats or "NOT" in str(ew.get("verdict", "")) or "no precursor" in str(ew.get("verdict", ""))
    out.append(check("early warnings are presented only when they beat chance", honest,
                     f"precursor rate {ew.get('precursor_pct')}% vs chance {ew.get('chance_pct')}%: {ew.get('verdict')}"))

    ev = summary.get("evaluation") or {}
    if not ev.get("ground_truth"):
        for name in ("detects most labelled failures", "High alerts are more often real than Medium, Medium than Low",
                     "High alerts are rare false alarms", "High alerts come before failures more often than chance"):
            out.append(check(name, None, "no labelled failures to score against"))
        return out
    inc, hi = ev.get("incident_level") or {}, ev.get("incident_level_high") or {}
    ent = ev.get("entity_level") or {}
    det = inc.get("detected_pct")
    if ent and ent.get("recall") is not None:            # OpenStack: one labelled failure per VM
        det = round(100 * ent["recall"], 1) if det is None else det
    out.append(check(f"detects >= {MIN_DETECTED_PCT:g}% of labelled failures", None if det is None else det >= MIN_DETECTED_PCT,
                     f"{det}% of {inc.get('ground_truth')} labelled failures overlap an anomaly"))
    p = ev.get("precision_by_severity") or {}
    ps = [p.get(k) for k in ("High", "Medium", "Low")]
    if all(x is not None for x in ps):
        out.append(check("High alerts are more often real than Medium, Medium than Low", ps[0] >= ps[1] >= ps[2],
                         f"precision High {ps[0]} / Medium {ps[1]} / Low {ps[2]}"))
    else:
        out.append(check("High alerts are more often real than Medium, Medium than Low", None, f"a level has no alerts: {ps}"))
    fa = hi.get("false_alarms_per_day")
    out.append(check(f"High alerts are rare false alarms (<= {MAX_HIGH_FALSE_ALARMS_PER_DAY:g} per day)",
                     None if fa is None else fa <= MAX_HIGH_FALSE_ALARMS_PER_DAY, f"{fa} false High alerts per day"))
    e, c = hi.get("early_pct"), hi.get("early_chance_pct")
    if e is not None and c is not None and inc.get("ground_truth", 0) >= 20:
        out.append(check("High alerts come before failures more often than chance", e > c,
                         f"{e}% of failures had a High alert before them vs {c}% of random moments"))
    else:
        out.append(check("High alerts come before failures more often than chance", None,
                         f"too few labelled failures to compare ({inc.get('ground_truth')})"))
    return out
