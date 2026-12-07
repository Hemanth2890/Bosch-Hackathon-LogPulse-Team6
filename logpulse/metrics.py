"""Key events & metrics: turns structured logs into per-window time series.

Window size is chosen automatically from the *active* time span (long silent gaps,
e.g. between two separate log captures, are cut out) so the same code works on a
15-minute OpenStack sample and on 7 months of BGL.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

CANDIDATE_WINDOWS = ["1s", "2s", "5s", "10s", "15s", "30s", "1min", "2min", "5min", "10min",
                     "15min", "30min", "1h", "2h", "3h", "6h", "12h", "1D", "2D", "7D"]


def segments(ts: pd.Series, span_frac: float = 0.05, min_gap: str = "1h") -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """Split the timeline at silent gaps longer than max(min_gap, span_frac * span)."""
    ts = ts.sort_values()
    span = ts.iloc[-1] - ts.iloc[0]
    gap = max(pd.Timedelta(min_gap), span * span_frac)
    breaks = ts.diff() > gap
    seg_id = breaks.cumsum()
    return [(g.iloc[0], g.iloc[-1]) for _, g in ts.groupby(seg_id.values)]


def choose_window(ts: pd.Series, target: int = 120) -> str:
    segs = segments(ts)
    active = sum(((e - s) for s, e in segs), pd.Timedelta(0))
    active = max(active, pd.Timedelta("1s"))
    best, best_err = CANDIDATE_WINDOWS[0], np.inf
    for w in CANDIDATE_WINDOWS:
        n = active / pd.Timedelta(w)
        err = abs(np.log(max(n, 1e-9) / target))
        if err < best_err:
            best, best_err = w, err
    return best


def window_index(ts: pd.Series, window: str) -> pd.DatetimeIndex:
    """All windows inside active segments (empty windows inside a segment are kept as 0)."""
    idx = []
    for s, e in segments(ts):
        idx.append(pd.date_range(s.floor(window), e.floor(window), freq=window))
    out = idx[0]
    for r in idx[1:]:
        out = out.append(r)
    return out.unique().sort_values()


def compute_metrics(df: pd.DataFrame, window: str, top_services: int = 8) -> pd.DataFrame:
    """Long table: one row per (window, scope). scope = 'system' or 'service'."""
    df = df.assign(window_start=df["timestamp"].dt.floor(window),
                   is_new_template=~df.duplicated(["template_id"]),  # df is time-sorted
                   is_warn=(df["severity"] == 1), is_err=(df["severity"] >= 2))
    full_idx = window_index(df["timestamp"], window)

    def agg(g: pd.DataFrame) -> pd.DataFrame:
        grp = g.groupby("window_start")
        out = pd.DataFrame({
            "log_count": grp.size(),
            "warn_count": grp["is_warn"].sum(),
            "error_count": grp["is_err"].sum(),
            "unique_templates": grp["template_id"].nunique(),
            "new_templates": grp["is_new_template"].sum(),
            "unique_entities": grp["entity"].nunique(),
            "label_count": grp["label"].sum(),
        })
        if g["latency_ms"].notna().any():
            lat = g.dropna(subset=["latency_ms"]).groupby("window_start")["latency_ms"]
            out["p50_latency_ms"] = lat.median()
            out["p95_latency_ms"] = lat.quantile(0.95)
            out["max_latency_ms"] = lat.max()
        else:
            out["p50_latency_ms"] = out["p95_latency_ms"] = out["max_latency_ms"] = np.nan
        out = out.reindex(full_idx)
        cnt_cols = ["log_count", "warn_count", "error_count", "unique_templates", "new_templates",
                    "unique_entities", "label_count"]
        out[cnt_cols] = out[cnt_cols].fillna(0).astype(int)
        out["error_rate"] = np.where(out["log_count"] > 0, out["error_count"] / out["log_count"].clip(lower=1), 0.0)
        out.index.name = "window_start"
        return out.reset_index()

    frames = []
    sys_m = agg(df)
    sys_m["scope"], sys_m["scope_value"] = "system", "all"
    frames.append(sys_m)
    for svc in df["service"].value_counts().head(top_services).index:
        m = agg(df[df["service"] == svc])
        m["scope"], m["scope_value"] = "service", svc
        frames.append(m)
    out = pd.concat(frames, ignore_index=True)
    out["system"] = df["system"].iloc[0]
    from .schema import METRIC_COLUMNS
    return out[METRIC_COLUMNS]


def template_matrix(df: pd.DataFrame, window: str, top_k: int = 60) -> pd.DataFrame:
    """windows x templates count matrix (top-k frequent templates + every WARN+ template)."""
    full_idx = window_index(df["timestamp"], window)
    freq = df["template_id"].value_counts()
    keep = set(freq.head(top_k).index) | set(df.loc[df["severity"] >= 1, "template_id"].unique())
    sub = df[df["template_id"].isin(keep)]
    m = pd.crosstab(sub["timestamp"].dt.floor(window), sub["template_id"])
    m = m.reindex(full_idx, fill_value=0)
    m.index.name = "window_start"
    m.columns = [f"t{c}" for c in m.columns]
    return m
