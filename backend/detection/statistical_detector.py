"""Past-only robust z-score detector on window metrics.

Fixes vs the earlier draft: a floor on the scale (a flat baseline no longer turns any +1
into an anomaly), and only volume is two-sided (fewer errors is not an anomaly).
Partial windows (f_coverage < min_coverage: first/last window of a log file) hold only part of
the traffic, so volume, rate and latency metrics are not flagged there (counts of errors still are).
"""
import numpy as np
import pandas as pd

# metric -> (scale floor, two-sided, "problem" metric that may trigger an incident alone)
METRICS = {
    "n_fatal": (1.0, False, True), "n_error": (1.0, False, True), "error_rate": (0.02, False, True),
    "n_warn": (1.0, False, False), "n_events": (2.0, True, False), "n_new_templates": (1.0, False, True),
    "latency_p95_ms": (10.0, False, True), "n_status_5xx": (1.0, False, True), "f_n_timeout": (1.0, False, True),
}
# metrics that are meaningless on a partially covered window
PARTIAL_UNSAFE = {"n_events", "error_rate", "latency_p95_ms", "n_warn"}


def robust_z(x: pd.Series, history: int, floor: float, min_hist: int = 5) -> pd.Series:
    x = x.astype(float)
    prev = x.shift(1)
    med = prev.rolling(history, min_periods=min_hist).median()
    mad = (prev - med).abs().rolling(history, min_periods=min_hist).median() * 1.4826
    scale = np.maximum(np.maximum(mad.fillna(0), floor), 0.1 * med.abs().fillna(0))
    return ((x - med) / scale).fillna(0.0)


def detect(win: pd.DataFrame, history: int = 20, threshold: float = 3.5, min_coverage: float = 0.5) -> pd.DataFrame:
    out = pd.DataFrame(index=win.index)
    partial = (win["f_coverage"] < min_coverage).to_numpy() if "f_coverage" in win else np.zeros(len(win), bool)
    reasons = [[] for _ in range(len(win))]
    flag, strong, zmax = (np.zeros(len(win), bool), np.zeros(len(win), bool), np.zeros(len(win)))
    for m, (floor, two_sided, problem) in METRICS.items():
        if m not in win or win[m].isna().all():
            continue
        z = robust_z(win[m], history, floor)
        zz = (z.abs() if two_sided else z).to_numpy()
        if m in PARTIAL_UNSAFE:
            zz = np.where(partial, 0.0, zz)
        hit = zz >= threshold
        zmax = np.maximum(zmax, np.clip(zz, 0, None))
        if problem:
            strong |= zz >= 2 * threshold
        for i in np.flatnonzero(hit):
            reasons[i].append(f"{m} {'drop' if z.iloc[i] < 0 else 'spike'} (z={z.iloc[i]:.1f}, value={win[m].iloc[i]:.3g})")
        flag |= hit
    out["stat_flag"], out["stat_strong"], out["stat_score"], out["stat_reasons"] = flag, strong, zmax, reasons
    return out
