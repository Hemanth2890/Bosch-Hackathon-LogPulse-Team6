"""Evaluation against ground truth only (label null = unknown, skipped).
  incident  detected (overlaps [gt.start - lookback, gt.end]), EARLY (a window incident
            starting >= 1 full window before the window holding gt.start), lead time,
            false alarms/day, precision; also for High severity only and per severity
  entity    flagged entities vs labelled entities (OpenStack VMs)
  window    precision/recall of flags and of the incident gate"""
import numpy as np
import pandas as pd


def _prf(y, p) -> dict:
    y, p = np.asarray(y, bool), np.asarray(p, bool)
    tp = (y & p).sum()
    pr, rc = (tp / p.sum() if p.sum() else 0.0), (tp / y.sum() if y.sum() else 0.0)
    return {"precision": round(float(pr), 3), "recall": round(float(rc), 3),
            "f1": round(float(2 * pr * rc / (pr + rc)) if pr + rc else 0.0, 3), "flagged": int(p.sum()), "positives": int(y.sum())}


def _hit(i: dict, gt: pd.DataFrame, lb: pd.Timedelta) -> bool:
    s, e = pd.Timestamp(i["start"]), pd.Timestamp(i["end"])
    return bool(((pd.to_datetime(gt["start"]) - lb <= e) & (pd.to_datetime(gt["end"]) >= s)).any())


def _incident(incs: list[dict], gt: pd.DataFrame, window: str, lb: pd.Timedelta, days: float) -> dict:
    step = pd.Timedelta(window)
    hit, early, leads, warnings = 0, 0, [], []
    for g in gt.itertuples():
        s0, e0 = pd.Timestamp(g.start), pd.Timestamp(g.end)
        m = [i for i in incs if pd.Timestamp(i["start"]) <= e0 and pd.Timestamp(i["end"]) >= s0 - lb]
        if m:
            hit += 1
            before = [i for i in m if i["kind"] == "window" and pd.Timestamp(i["start"]) <= s0.floor(window) - step]
            if before:
                first = min(before, key=lambda i: pd.Timestamp(i["start"]))
                lead = (s0 - pd.Timestamp(first["start"])).total_seconds()
                early += 1
                leads.append(lead)
                warnings.append({"incident_id": g.incident_id, "incident_start": str(s0), "label_type": g.label_type,
                                 "warning_anomaly_id": first.get("anomaly_id"), "warning_start": str(first["start"]),
                                 "lead_min": round(lead / 60, 1), "severity": first["severity"], "signal": first["signal"],
                                 "evidence_event_ids": first["evidence_event_ids"][:3]})
    fa = sum(not _hit(i, gt, lb) for i in incs)
    return {"ground_truth": len(gt), "detected_pct": round(100 * hit / len(gt), 1), "early_pct": round(100 * early / len(gt), 1),
            "median_lead_min": round(float(np.median(leads)) / 60, 1) if leads else None, "incidents": len(incs),
            "false_alarms": fa, "false_alarms_per_day": round(fa / days, 2),
            "precision": round(1 - fa / len(incs), 3) if incs else None, "_warnings": warnings}


def evaluate(df, win, incs, gt, ents, window, lookback) -> dict:
    if not df["_lab"].any():
        return {"ground_truth": False, "note": "no labels: accuracy not claimed"}
    lab = df[df["_lab"]]
    days = max((lab["ts"].max() - lab["ts"].min()).total_seconds() / 86400, 1e-9)
    res = {"ground_truth": True}
    if gt is not None and len(gt):
        res["incident_level"] = _incident(incs, gt, window, lookback, days)
        res["early_warnings"] = res["incident_level"].pop("_warnings")
        res["incident_level_high"] = _incident([i for i in incs if i["severity"] == "High"], gt, window, lookback, days)
        res["incident_level_high"].pop("_warnings")
        res["precision_by_severity"] = {s: round(float(np.mean([_hit(i, gt, lookback) for i in incs if i["severity"] == s])), 3)
                                        for s in ("High", "Medium", "Low") if any(i["severity"] == s for i in incs)}
    kw = win["label"].notna()
    if kw.any():
        y = win.loc[kw, "label"] == 1
        res["window_level"] = {"any_flag": _prf(y, win.loc[kw, "flag"]), "incident_gate": _prf(y, win.loc[kw, "incident"])}
    if ents is not None and len(ents) and ents["label"].notna().any():
        flagged = {i["scope_value"] for i in incs if i["kind"] == "entity"}
        e = ents[ents["label"].notna()]
        res["entity_level"] = _prf(e["label"] == 1, e["entity_id"].isin(flagged))
    return res
