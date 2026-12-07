"""Anomaly detection. ML/statistics only: no LLM in the detection path, so results are
reproducible.

Window level (is this time window abnormal?)
  1. statistical  causal robust z-score (rolling median / MAD) on error count, error rate,
                  warnings, volume, new templates and p95 latency
  2. iforest      Isolation Forest on the window x template-count matrix + metrics
  3. novelty      never-before-seen WARN+ templates after a warm-up period
  The ensemble votes; each flagged window carries human-readable reasons.

Line level (which lines are the evidence?)
  score = severity + template rarity + novelty, used to rank evidence and evaluated
  against per-line labels.

Normal vs real anomaly
  A spike whose dominant template spikes at the same hour on >= 3 different days is
  tagged `recurring` (e.g. a nightly cron/logrotate burst) and down-weighted.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

# metric -> (floor for the MAD-based scale, two-sided?)
STAT_METRICS = {
    "error_count": (1.0, False),
    "error_rate": (0.02, False),
    "warn_count": (1.0, False),
    "log_count": (2.0, True),
    "new_templates": (1.0, False),
    "p95_latency_ms": (10.0, False),
}


def robust_z(x: pd.Series, history: int, floor: float, min_hist: int = 5) -> pd.Series:
    """Causal robust z-score: compares each window only with the `history` windows before
    it (rolling median / MAD), so it can run online and never peeks at the future."""
    x = x.astype(float)
    prev = x.shift(1)
    med = prev.rolling(history, min_periods=min_hist).median()
    mad = (prev - med).abs().rolling(history, min_periods=min_hist).median() * 1.4826
    scale = np.maximum(np.maximum(mad.fillna(0), floor), 0.1 * med.abs().fillna(0))
    z = (x - med) / scale
    return z.fillna(0.0)


def statistical_detector(win: pd.DataFrame, history: int, threshold: float) -> pd.DataFrame:
    out = pd.DataFrame(index=win.index)
    reasons = [[] for _ in range(len(win))]
    flag = np.zeros(len(win), dtype=bool)
    zmax = np.zeros(len(win))
    for m, (floor, two_sided) in STAT_METRICS.items():
        if m not in win or win[m].isna().all():
            continue
        z = robust_z(win[m], history, floor)
        out[f"z_{m}"] = z
        hit = (z.abs() if two_sided else z) >= threshold
        zmax = np.maximum(zmax, (z.abs() if two_sided else z).clip(lower=0).to_numpy())
        for i in np.flatnonzero(hit.to_numpy()):
            direction = "drop" if z.iloc[i] < 0 else "spike"
            reasons[i].append(f"{m} {direction} (robust z={z.iloc[i]:.1f}, value={win[m].iloc[i]:.3g})")
        flag |= hit.to_numpy()
    out["stat_flag"] = flag
    out["stat_score"] = zmax
    out["stat_reasons"] = reasons
    return out


def iforest_detector(win: pd.DataFrame, tmat: pd.DataFrame, contamination: float, seed: int = 42) -> pd.DataFrame:
    out = pd.DataFrame(index=win.index)
    if len(win) < 20:
        out["if_flag"], out["if_score"] = False, 0.0
        return out
    feats = np.log1p(tmat.to_numpy(dtype=float))
    extra = win[["log_count", "error_rate", "warn_count", "new_templates"]].copy()
    extra["log_count"] = np.log1p(extra["log_count"])
    extra["warn_count"] = np.log1p(extra["warn_count"])
    if win["p95_latency_ms"].notna().any():
        extra["p95_latency_ms"] = win["p95_latency_ms"].fillna(win["p95_latency_ms"].median())
    X = np.hstack([feats, extra.to_numpy(dtype=float)])
    X = StandardScaler().fit_transform(X)
    X = np.nan_to_num(X)
    model = IsolationForest(n_estimators=300, contamination=contamination, random_state=seed)
    model.fit(X)
    score = -model.score_samples(X)
    out["if_score"] = (score - score.min()) / (score.max() - score.min() + 1e-12)
    out["if_flag"] = model.predict(X) == -1
    return out


def novelty_detector(df: pd.DataFrame, win_index: pd.Index, window: str, warmup_frac: float = 0.2) -> pd.DataFrame:
    """Flags windows where a WARN+ template appears for the first time after warm-up."""
    t0, t1 = df["timestamp"].min(), df["timestamp"].max()
    warm_end = t0 + (t1 - t0) * warmup_frac
    first = df.drop_duplicates("template_id")
    novel = first[(first["timestamp"] > warm_end) & (first["severity"] >= 1)]
    per_win = novel.groupby(novel["timestamp"].dt.floor(window))["template"].apply(list)
    out = pd.DataFrame(index=win_index)
    out["novel_templates"] = [per_win.get(w, []) for w in win_index]
    out["novelty_flag"] = out["novel_templates"].str.len() > 0
    return out


def line_scores(df: pd.DataFrame, warmup_frac: float = 0.2) -> pd.Series:
    """0..1 per-line anomaly score: 0.5 severity + 0.35 template rarity + 0.15 novelty."""
    n = len(df)
    counts = df["template_id"].map(df["template_id"].value_counts())
    rarity = (-np.log(counts / n) / np.log(max(n, 2))).clip(0, 1)
    t0, t1 = df["timestamp"].min(), df["timestamp"].max()
    warm_end = t0 + (t1 - t0) * warmup_frac
    first = ~df.duplicated("template_id")
    novel = first & (df["timestamp"] > warm_end)
    return (0.5 * df["severity"] / 3 + 0.35 * rarity + 0.15 * novel.astype(float)).astype(float)


def recurring_flags(df: pd.DataFrame, win: pd.DataFrame, window: str, min_days: int = 3) -> pd.Series:
    """True for flagged windows whose dominant template spikes at the same hour on >= min_days days."""
    res = pd.Series(False, index=win.index)
    if pd.Timedelta(window) >= pd.Timedelta("1D"):
        return res
    span_days = (df["timestamp"].max() - df["timestamp"].min()).days
    if span_days < min_days:
        return res
    tw = df["timestamp"].dt.floor(window)
    per_tmpl_win = df.groupby([tw, "template_id"]).size()
    for i, row in win[win["flag"]].iterrows():
        w = row["window_start"]
        try:
            top_t = per_tmpl_win.loc[w].idxmax()
        except KeyError:
            continue
        series = per_tmpl_win.xs(top_t, level="template_id")
        thresh = max(3, series.median() * 3)
        spikes = series[series >= thresh]
        same_hour = spikes[spikes.index.hour == w.hour]
        if same_hour.index.normalize().nunique() >= min_days:
            res.loc[i] = True
    return res


def detect(df: pd.DataFrame, metrics: pd.DataFrame, tmat: pd.DataFrame, window: str, cfg: dict) -> pd.DataFrame:
    """Runs all detectors on the system-scope series. Returns one row per window."""
    win = metrics[metrics["scope"] == "system"].reset_index(drop=True)
    stat = statistical_detector(win, cfg["history_windows"], cfg["zscore_threshold"])
    tm = tmat.reindex(win["window_start"]).fillna(0)
    tm.index = win.index
    iso = iforest_detector(win, tm, cfg["iforest_contamination"])
    nov = novelty_detector(df, pd.Index(win["window_start"]), window)
    nov.index = win.index
    out = pd.concat([win, stat, iso, nov], axis=1)
    out["votes"] = out[["stat_flag", "if_flag", "novelty_flag"]].sum(axis=1)
    out["flag"] = out["votes"] >= 1
    # 0..1 ensemble score used for ranking
    out["score"] = (np.clip(out["stat_score"] / (2 * cfg["zscore_threshold"]), 0, 1) * 0.45
                    + out["if_score"] * 0.35 + out["novelty_flag"].astype(float) * 0.2)
    out["recurring"] = recurring_flags(df, out, window)
    out.loc[out["recurring"], "score"] *= 0.5
    return out
