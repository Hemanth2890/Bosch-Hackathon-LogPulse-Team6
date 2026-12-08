"""Is the Recommendation Agent right? Scored on the held-out last 40% of time (nothing was learned there),
against simple baselines, using the labelled incidents (schema `incidents`) as ground truth.

coverage    share of anomalies that got at least one recommendation
diagnosis   on anomalies that overlap a labelled incident: is the first action's category the incident's
            category (label_type -> category from the playbook)? Baseline: always the most common category
            of the training period.
recovery    when the diagnosis is right: |log10(predicted / actual)| duration error. Baseline: the median of
            all past incidents regardless of category.
confidence  does confidence separate real incidents from false alarms? (AUC; 0.5 = no better than chance)
priority    share of High / Medium / Low first actions that are on real incidents
prevention  recommendations made from predicted risks: share followed by a labelled incident within the
            prediction horizon, against the same share for every window of the period (chance)
evidence    every cited event_id must exist in the events
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from backend.recommendation import playbook as pb
from backend.recommendation.evidence import History, overlaps


def auc(pos: np.ndarray, neg: np.ndarray) -> float | None:
    if not len(pos) or not len(neg):
        return None
    ranks = pd.Series(np.concatenate([pos, neg])).rank().to_numpy()
    return float((ranks[: len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def evaluate(rec: pd.DataFrame, anoms: pd.DataFrame, incidents: pd.DataFrame | None, ix, ds: str, cut) -> dict:
    out = {"held_out_from": str(cut)}
    known = set(ix.event_id)
    cited = [e for s in rec["evidence_event_ids"] for e in json.loads(s)]
    out["evidence"] = {"cited": len(cited), "missing_from_events": sum(e not in known for e in cited),
                       "rows_without_evidence": int((rec["evidence_event_ids"] == "[]").sum())}
    first = rec[(rec["rank"] == 1) & (rec["source_kind"] == "anomaly")].set_index("source_id")
    out["prevention"] = prevention(rec, incidents)
    out["coverage"] = {"anomalies": len(anoms), "with_recommendation": int(anoms["anomaly_id"].isin(first.index).sum())}
    if incidents is None or not len(incidents) or first.empty:
        out["diagnosis"] = {"note": "no labelled incidents: accuracy not claimed"}
        return out

    cat = pb.category_of_label(ds)
    inc = incidents.assign(category=incidents["label_type"].map(cat))
    test = anoms[(anoms["end"] >= cut) & anoms["anomaly_id"].isin(first.index)]
    hist = History(incidents, ds)
    diag, recov, pos, neg, prio = [], [], [], [], []
    for a in test.itertuples():
        r = first.loc[a.anomaly_id]
        hit = inc[overlaps(a.start, a.end, inc)]
        prio.append((r["priority"], not hit.empty))
        if hit.empty:
            neg.append(r["confidence"])
            continue
        pos.append(r["confidence"])
        main = hit.loc[hit["n_events"].astype(float).idxmax()]
        if pd.isna(main["category"]):
            diag.append({"mapped": False})
            continue
        ok = r["category"] == main["category"]
        diag.append({"mapped": True, "ok": ok, "any": r["category"] in set(hit["category"]), "true": main["category"],
                     "pred": r["category"]})
        if ok and pd.notna(r["expected_recovery_s"]):
            actual = (main["end"] - main["start"]).total_seconds()
            base = hist.recovery(None, a.end)
            err = abs(np.log10((r["expected_recovery_s"] + 1) / (actual + 1)))
            berr = abs(np.log10((base["median"] + 1) / (actual + 1))) if "median" in base else np.nan
            recov.append((err, berr))

    d = pd.DataFrame(diag)
    if len(d) and d["mapped"].any():
        m = d[d["mapped"]]
        train_cats = inc[inc["end"] < cut]["category"].dropna()
        majority = train_cats.mode().iat[0] if len(train_cats) else None
        out["diagnosis"] = {
            "anomalies_on_real_incidents": len(d), "with_known_category": len(m),
            "top1_accuracy": round(float(m["ok"].mean()), 3),
            "matches_any_overlapping_incident": round(float(m["any"].mean()), 3),
            "baseline_majority_category": majority,
            "baseline_accuracy": round(float((m["true"] == majority).mean()), 3),
            "most_common_mistakes": m[~m["ok"].astype(bool)].groupby(["true", "pred"]).size()
                                     .sort_values(ascending=False).head(5).rename("n").reset_index().to_dict("records")}
    else:
        out["diagnosis"] = {"anomalies_on_real_incidents": len(d),
                            "note": "no labelled incident with a known category in the held-out period: accuracy not claimed"}
    if recov:
        e = np.array(recov, float)
        out["recovery"] = {"n": len(e), "median_error_x": round(float(10 ** np.nanmedian(e[:, 0])), 2),
                           "within_3x": round(float(np.mean(e[:, 0] <= np.log10(3))), 3),
                           "baseline_median_error_x": round(float(10 ** np.nanmedian(e[:, 1])), 2),
                           "baseline_within_3x": round(float(np.nanmean(e[:, 1] <= np.log10(3))), 3),
                           "note": "actual = first to last labelled line of the incident (proxy for recovery)"}
    a = auc(np.array(pos, float), np.array(neg, float))
    out["confidence"] = {"mean_on_real_incidents": round(float(np.mean(pos)), 3) if pos else None,
                         "mean_on_false_alarms": round(float(np.mean(neg)), 3) if neg else None,
                         "auc_real_vs_false_alarm": None if a is None else round(a, 3)}
    p = pd.DataFrame(prio, columns=["priority", "real"])
    out["priority"] = {lvl: {"n": int((p["priority"] == lvl).sum()),
                             "share_real": round(float(p.loc[p["priority"] == lvl, "real"].mean()), 3)
                             if (p["priority"] == lvl).any() else None} for lvl in ("High", "Medium", "Low")}
    out["priority"]["all"] = {"n": len(p), "share_real": round(float(p["real"].mean()), 3) if len(p) else None}
    return out


def prevention(rec: pd.DataFrame, incidents: pd.DataFrame | None, horizon: str = "30min") -> dict | None:
    """Is a predicted-risk recommendation followed by a labelled incident within the horizon, more often than chance?"""
    pr = rec[(rec["rank"] == 1) & (rec["source_kind"] == "prediction")]
    if pr.empty or incidents is None or not len(incidents):
        return None
    starts = np.sort(incidents["start"].to_numpy("datetime64[ns]"))
    h = np.timedelta64(pd.Timedelta(horizon))

    def followed(ts: np.ndarray) -> np.ndarray:
        i = np.searchsorted(starts, ts, "right")
        nxt = np.where(i < len(starts), starts[np.minimum(i, len(starts) - 1)], np.datetime64("NaT"))
        return (nxt - ts) <= h

    t = pr["as_of"].to_numpy("datetime64[ns]")
    grid = np.arange(t.min(), t.max(), np.timedelta64(5, "m")) if len(t) > 1 else t
    out = {"recommendations": len(pr), "followed_by_incident": round(float(followed(t).mean()), 3),
           "chance": round(float(followed(grid).mean()), 3), "horizon": horizon}
    for lvl in ("High", "Medium"):
        g = pr["priority"] == lvl
        if g.any():
            out[f"followed_{lvl}"] = round(float(followed(t[g.to_numpy()]).mean()), 3)
    return out
