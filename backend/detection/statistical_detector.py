"""Statistical detector on window metrics: z-score with mean and standard deviation.

For every metric, each window is compared ONLY with the previous `history` windows (no
peeking at the future):

    standard z-score   z  = (x - mean) / std             classic 3-sigma rule (z >= 3)
    robust z-score     zr = (x - median) / (1.4826 * MAD)  same idea, not skewed by past spikes

A metric fires when z >= z_std_threshold (3.0) OR zr >= z_threshold (3.5). Both scores,
the baseline mean and the standard deviation are kept for every window and written into
each anomaly's explanation ("n_error spike: value=128, mean=3.2, std=1.1, z=113.6 ...").

Guards: a floor on the std/scale (a flat baseline does not turn +1 into an anomaly), and
only volume is two-sided (fewer errors is not an anomaly).
"""
import numpy as np
import pandas as pd

# metric -> (floor for std / scale, two-sided, "problem" metric that may trigger an incident alone)
METRICS = {
    "n_fatal": (1.0, False, True), "n_error": (1.0, False, True), "error_rate": (0.02, False, True),
    "n_warn": (1.0, False, False), "n_events": (2.0, True, False), "n_new_templates": (1.0, False, True),
    "latency_p95_ms": (10.0, False, True), "n_status_5xx": (1.0, False, True), "f_n_timeout": (1.0, False, True),
}


def rolling_stats(x: pd.Series, history: int, min_hist: int = 5) -> tuple[pd.Series, pd.Series]:
    """Past-only rolling mean and standard deviation (window i uses windows i-history .. i-1)."""
    prev = x.astype(float).shift(1)
    return prev.rolling(history, min_periods=min_hist).mean(), prev.rolling(history, min_periods=min_hist).std()


def standard_z(x: pd.Series, history: int, floor: float, min_hist: int = 5) -> tuple[pd.Series, pd.Series, pd.Series]:
    """(z, mean, std) with z = (x - mean) / max(std, floor)."""
    mean, std = rolling_stats(x, history, min_hist)
    z = (x.astype(float) - mean) / np.maximum(std.fillna(0), floor)
    return z.fillna(0.0), mean, std


def robust_z(x: pd.Series, history: int, floor: float, min_hist: int = 5) -> pd.Series:
    x = x.astype(float)
    prev = x.shift(1)
    med = prev.rolling(history, min_periods=min_hist).median()
    mad = (prev - med).abs().rolling(history, min_periods=min_hist).median() * 1.4826
    scale = np.maximum(np.maximum(mad.fillna(0), floor), 0.1 * med.abs().fillna(0))
    return ((x - med) / scale).fillna(0.0)


def detect(win: pd.DataFrame, history: int = 20, threshold: float = 3.5, std_threshold: float = 3.0) -> pd.DataFrame:
    out = pd.DataFrame(index=win.index)
    reasons = [[] for _ in range(len(win))]
    flag, strong, zmax = np.zeros(len(win), bool), np.zeros(len(win), bool), np.zeros(len(win))
    for m, (floor, two_sided, problem) in METRICS.items():
        if m not in win or win[m].isna().all():
            continue
        zs, mean, std = standard_z(win[m], history, floor)
        zr = robust_z(win[m], history, floor)
        out[f"mean_{m}"], out[f"std_{m}"], out[f"z_{m}"], out[f"zr_{m}"] = mean, std, zs, zr
        a_s = (zs.abs() if two_sided else zs).to_numpy()
        a_r = (zr.abs() if two_sided else zr).to_numpy()
        hit = (a_s >= std_threshold) | (a_r >= threshold)
        zmax = np.maximum(zmax, np.clip(np.maximum(a_s, a_r), 0, None))
        if problem:
            strong |= a_r >= 2 * threshold        # extreme = robust z >= 7 (a single past spike cannot inflate it)
        for i in np.flatnonzero(hit):
            # direction of the score that actually fired (one-sided metrics can only spike)
            fired = zs.iloc[i] if a_s[i] >= std_threshold else zr.iloc[i]
            direction = "drop" if (two_sided and fired < 0) else "spike"
            reasons[i].append(f"{m} {direction}: value={win[m].iloc[i]:.3g}, mean={mean.iloc[i]:.3g}, "
                              f"std={std.iloc[i]:.3g}, z={zs.iloc[i]:.1f} (robust z={zr.iloc[i]:.1f})")
        flag |= hit
    out["stat_flag"], out["stat_strong"], out["stat_score"], out["stat_reasons"] = flag, strong, zmax, reasons
    return out
