"""Early-warning signals: what shows up *before* failures?

Targets ("failure onsets") are the first anomaly-labelled line after a quiet period
(gold labels where the dataset has them, silver labels otherwise, detected incidents
as a last resort). For each onset we look back `lookback` and ask:
  * template precursors: which templates appear in the look-back far more often than
    in a random interval of the same length (lift), how many onsets they precede
    (support) and how early (lead time)?
  * metric precursors: are warnings / errors / volume / latency elevated in the
    windows before onsets compared to normal windows?
These findings feed Day 2's prediction model as candidate features.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def failure_onsets(df: pd.DataFrame, lookback: pd.Timedelta, incidents: list[dict] | None = None) -> tuple[pd.DataFrame, str]:
    pos = df[df["label"] == 1]
    source = df["label_source"].iloc[0] if len(df) else "none"
    if pos.empty and incidents:
        on = pd.DataFrame({"timestamp": pd.to_datetime([i["start"] for i in incidents if i["risk"] != "Low"])})
        return on.sort_values("timestamp").reset_index(drop=True), "detected incidents"
    if pos.empty:
        return pd.DataFrame(columns=["timestamp"]), source
    gap = pos["timestamp"].diff()
    onsets = pos[(gap.isna()) | (gap > lookback)]
    return onsets.reset_index(drop=True), f"{source} labels"


def template_precursors(df: pd.DataFrame, onsets: pd.DataFrame, lookback: pd.Timedelta,
                        min_support: int = 2, top: int = 10) -> list[dict]:
    if onsets.empty:
        return []
    ts = df["timestamp"]
    # baseline: share of look-back-sized slots (over the active timeline) containing each template
    slot = df["timestamp"].dt.floor(max(lookback, pd.Timedelta("1s")))
    n_slots = max(slot.nunique(), 1)
    base = df.assign(_slot=slot).groupby("template_id")["_slot"].nunique() / n_slots

    hits: dict[int, list[float]] = {}
    examples: dict[int, dict] = {}
    for _, o in onsets.iterrows():
        t0 = o["timestamp"]
        pre = df[(ts >= t0 - lookback) & (ts < t0)]
        if pre.empty:
            continue
        firsts = pre.drop_duplicates("template_id")
        for r in firsts.itertuples():
            lead = (t0 - r.timestamp).total_seconds()
            hits.setdefault(r.template_id, []).append(lead)
            if r.template_id not in examples:
                examples[r.template_id] = {
                    "precursor_line": str(r.raw)[:300], "precursor_time": str(r.timestamp),
                    "failure_line": str(o.get("raw", ""))[:300], "failure_time": str(t0),
                }
    n_on = len(onsets)
    min_support = min(min_support, max(1, n_on // 10)) if n_on < 20 else min_support
    tmpl = df.drop_duplicates("template_id").set_index("template_id")
    label_rate = df.groupby("template_id")["label"].mean()
    rows = []
    for tid, leads in hits.items():
        sup = len(leads)
        if sup < min_support:
            continue
        p_pre = sup / n_on
        lift = p_pre / max(base.get(tid, 1e-9), 1e-9)
        rows.append({
            "template_id": int(tid), "template": tmpl.at[tid, "template"], "level": tmpl.at[tid, "level"],
            "service": tmpl.at[tid, "service"],
            "support": sup, "onsets": n_on, "precedes_pct": round(100 * p_pre, 1),
            "baseline_pct": round(100 * float(base.get(tid, 0)), 1), "lift": round(float(lift), 2),
            "median_lead_s": round(float(np.median(leads)), 1),
            "is_failure_template": bool(label_rate.get(tid, 0) >= 0.5),
            "example": examples[tid],
        })
    rows = [r for r in rows if r["lift"] > 1.0]
    rows.sort(key=lambda r: (not r["is_failure_template"], r["lift"] * np.log1p(r["support"])), reverse=True)
    # precursors that are not themselves failure lines are the actionable early signals
    return rows[:top]


def metric_precursors(wins: pd.DataFrame, onsets: pd.DataFrame, window: str, lookback_windows: int) -> list[dict]:
    if onsets.empty:
        return []
    w = pd.Timedelta(window)
    starts = wins["window_start"]
    pre_mask = pd.Series(False, index=wins.index)
    onset_mask = pd.Series(False, index=wins.index)
    for t0 in onsets["timestamp"]:
        ow = t0.floor(window)
        onset_mask |= starts == ow
        pre_mask |= (starts < ow) & (starts >= ow - lookback_windows * w)
    pre_mask &= ~onset_mask
    normal = ~(pre_mask | onset_mask) & (wins["label_count"] == 0)
    out = []
    for m in ["warn_count", "error_count", "error_rate", "log_count", "new_templates", "unique_entities", "p95_latency_ms"]:
        if m not in wins or wins[m].isna().all() or pre_mask.sum() == 0 or normal.sum() == 0:
            continue
        pre, base = wins.loc[pre_mask, m].mean(), wins.loc[normal, m].mean()
        if pd.isna(pre) or pd.isna(base):
            continue
        ratio = pre / base if base > 0 else (np.inf if pre > 0 else 1.0)
        out.append({"metric": m, "pre_failure_mean": round(float(pre), 3), "normal_mean": round(float(base), 3),
                    "ratio": None if np.isinf(ratio) else round(float(ratio), 2),
                    "elevated": bool(ratio > 1.25), "pre_windows": int(pre_mask.sum()), "normal_windows": int(normal.sum())})
    out.sort(key=lambda r: -(r["ratio"] or 1e9))
    return out


def entity_hotspots(df: pd.DataFrame, top: int = 8) -> dict:
    out = {}
    for col in ["entity", "entity_group", "service"]:
        sub = df[df[col].notna()]
        if sub.empty:
            continue
        g = sub.groupby(col).agg(lines=("line_id", "size"), anomalies=("label", "sum"),
                                 errors=("severity", lambda s: int((s >= 2).sum())),
                                 warns=("severity", lambda s: int((s == 1).sum())))
        g["anomaly_rate"] = (g["anomalies"] / g["lines"]).round(3)
        g = g.sort_values(["anomalies", "errors", "warns"], ascending=False).head(top)
        out[col] = g.reset_index().to_dict(orient="records")
    return out
