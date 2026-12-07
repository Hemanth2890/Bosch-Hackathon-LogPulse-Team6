"""Evaluation against ground truth only (label null = unknown, skipped).
  incident  detected (overlaps [gt.start - lookback, gt.end]), EARLY (a window incident
            starting >= 1 full window before the window holding gt.start), lead time,
            false alarms/day, precision; also for High severity only and per severity;
            early_chance_pct = how often a random incident-free moment has an alert in the same
            look-back span: "early" only means something if early_pct is clearly above it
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


def _chance(incs, gt, win, window, lb, n=2000, seed=0):
    if not incs or win is None or not len(win):
        return None
    step = pd.Timedelta(window)
    gs, ge = pd.to_datetime(gt["start"]).to_numpy(), pd.to_datetime(gt["end"]).to_numpy()
    st = np.sort(np.array([np.datetime64(pd.Timestamp(i["start"])) for i in incs if i["kind"] == "window"]))
    t = win.loc[win["n_events"] > 0, "window_start"].to_numpy()
    if not len(st) or not len(t):
        return None
    t = t[np.random.default_rng(seed).choice(len(t), min(n, len(t)), replace=False)]
    far = np.timedelta64(int((lb + step).value), "ns")
    t = t[[not ((x >= gs - far) & (x <= ge + far)).any() for x in t]]
    if not len(t):
        return None
    a = np.searchsorted(st, t - np.timedelta64(int(lb.value), "ns"))
    b = np.searchsorted(st, t - np.timedelta64(int(step.value), "ns"), side="right")
    return round(100 * float(np.mean(b > a)), 1)


def _incident(incs: list[dict], gt: pd.DataFrame, window: str, lb: pd.Timedelta, days: float, win=None) -> dict:
    step = pd.Timedelta(window)
    hit, early, leads = 0, 0, []
    for g in gt.itertuples():
        s0, e0 = pd.Timestamp(g.start), pd.Timestamp(g.end)
        m = [i for i in incs if pd.Timestamp(i["start"]) <= e0 and pd.Timestamp(i["end"]) >= s0 - lb]
        if m:
            hit += 1
            before = [pd.Timestamp(i["start"]) for i in m if i["kind"] == "window" and pd.Timestamp(i["start"]) <= s0.floor(window) - step]
            if before:
                early += 1
                leads.append((s0 - min(before)).total_seconds())
    fa = sum(not _hit(i, gt, lb) for i in incs)
    return {"ground_truth": len(gt), "detected_pct": round(100 * hit / len(gt), 1), "early_pct": round(100 * early / len(gt), 1),
            "early_chance_pct": _chance(incs, gt, win, window, lb),
            "median_lead_min": round(float(np.median(leads)) / 60, 1) if leads else None, "incidents": len(incs),
            "false_alarms": fa, "false_alarms_per_day": round(fa / days, 2),
            "precision": round(1 - fa / len(incs), 3) if incs else None}


def evaluate(df, win, incs, gt, ents, window, lookback) -> dict:
    if not df["_lab"].any():
        return {"ground_truth": False, "note": "no labels: accuracy not claimed"}
    lab = df[df["_lab"]]
    days = max((lab["ts"].max() - lab["ts"].min()).total_seconds() / 86400, 1e-9)
    res = {"ground_truth": True}
    if gt is not None and len(gt):
        res["incident_level"] = _incident(incs, gt, window, lookback, days, win)
        res["incident_level_high"] = _incident([i for i in incs if i["severity"] == "High"], gt, window, lookback, days, win)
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
