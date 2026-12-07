"""Evaluation against labels.

gold   = the dataset's own ground truth (BGL per line; OpenStack instance list on full data).
silver = curated severity rules. Silver evaluation is a *consistency check*, not accuracy:
         the line score uses severity too, so agreement there is partly by construction.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, precision_recall_fscore_support, roc_auc_score


def _prf(y, p) -> dict:
    y, p = np.asarray(y, bool), np.asarray(p, bool)
    pr, rc, f1, _ = precision_recall_fscore_support(y, p, average="binary", zero_division=0)
    return {"precision": round(float(pr), 3), "recall": round(float(rc), 3), "f1": round(float(f1), 3),
            "flagged": int(p.sum()), "positives": int(y.sum()), "n": int(len(y))}


def evaluate(df: pd.DataFrame, wins: pd.DataFrame, line_score: pd.Series, onsets: pd.DataFrame,
             window: str, lookback_windows: int) -> dict:
    source = df["label_source"].iloc[0]
    res: dict = {"label_source": source, "positives_lines": int(df["label"].sum()), "lines": int(len(df))}
    if source == "silver":
        res["caveat"] = ("Silver labels come from curated severity rules; scores that use severity "
                         "agree with them partly by construction. Treat as a consistency check.")
    if df["label"].sum() == 0:
        res["note"] = "No positive labels in this data: precision/recall not defined."
        return res

    # ---- line level
    y = df["label"].astype(int).to_numpy()
    ll = {}
    ll["line_score"] = {"average_precision": round(float(average_precision_score(y, line_score)), 3),
                        "roc_auc": round(float(roc_auc_score(y, line_score)), 3) if 0 < y.sum() < len(y) else None}
    k = int(y.sum())
    topk = np.argsort(-line_score.to_numpy(), kind="stable")[:k]
    ll["line_score"]["precision_at_k"] = round(float(y[topk].mean()), 3)
    ll["baseline_level_fatal"] = _prf(y, df["level"] == "FATAL")
    ll["baseline_level_error_plus"] = _prf(y, df["severity"] >= 2)
    ll["random_ap"] = round(float(y.mean()), 3)
    res["line_level"] = ll

    # ---- window level
    yw = wins["label_count"] > 0
    wl = {name: _prf(yw, wins[col] if col != "votes2" else wins["votes"] >= 2)
          for name, col in [("statistical", "stat_flag"), ("isolation_forest", "if_flag"),
                            ("novelty", "novelty_flag"), ("ensemble_any_vote", "flag"), ("ensemble_2plus_votes", "votes2")]}
    wl["baseline_any_error_line"] = _prf(yw, wins["error_count"] > 0)
    res["window_level"] = wl

    # ---- onset level: was the failure flagged at or before it happened?
    w = pd.Timedelta(window)
    flagged_starts = wins.loc[wins["flag"], "window_start"]
    det, early, leads = 0, 0, []
    for t0 in onsets["timestamp"]:
        ow = t0.floor(window)
        near = flagged_starts[(flagged_starts <= ow) & (flagged_starts >= ow - lookback_windows * w)]
        if len(near):
            det += 1
            before = near[near < ow]
            if len(before):
                early += 1
                leads.append((t0 - before.min()).total_seconds())
    n = len(onsets)
    res["onset_level"] = {
        "onsets": n, "detected": det, "detected_pct": round(100 * det / n, 1) if n else None,
        "flagged_before_onset": early, "early_pct": round(100 * early / n, 1) if n else None,
        "median_lead_s": round(float(np.median(leads)), 1) if leads else None,
        "lookback": str(lookback_windows * w),
    }
    return res
