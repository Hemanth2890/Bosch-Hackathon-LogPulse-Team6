"""events -> `windows` table (schema.py), one row per dataset x scope x window.

- Empty windows are kept (n_events = 0) inside each active stretch of the timeline;
  silent gaps longer than max(1 h, 5% of the span) are cut (e.g. separate captures).
- Scopes: all, service (busiest N), rack (busiest N, BGL).
- Extra numeric features (allowed `f_` columns): f_n_restart, f_n_timeout (slide step 3:
  restarts / timeouts, detected on the template text), f_n_label_pos (evaluation only),
  f_coverage = share of the window inside a log capture (< 1 for the first/last window of a
  file: its counts are partial, so detectors must not read them as a volume drop).
"""
import json

import numpy as np
import pandas as pd

COLS = ["ts", "service", "host", "rack", "level", "severity", "template_id", "template",
        "latency_ms", "status_code", "duration_s", "duration_kind", "label", "label_type", "event_id", "entity_id"]
RESTART = r"\brestart(?:ed|ing)?\b|\breboot(?:ed|ing)?\b"
TIMEOUT = r"\btime[\s_-]?out\b|\btimed out\b"


def load_events(path, extra=()) -> pd.DataFrame:
    import pyarrow.parquet as pq
    have = set(pq.read_schema(path).names)
    df = pd.read_parquet(path, columns=[c for c in COLS + list(extra) if c in have])
    for c in ("service", "host", "rack", "level", "template_id", "template"):
        df[c] = df[c].astype("category")
    return df.sort_values(["ts", "event_id"], kind="stable").reset_index(drop=True)


def prepare(df: pd.DataFrame, window: str) -> pd.DataFrame:
    """Per-event helper columns (computed once, reused by detectors)."""
    sev = df["severity"].astype("int8")
    tpl = df["template"].cat.categories.to_series()
    restart = df["template"].cat.codes.map(dict(enumerate(tpl.str.contains(RESTART, case=False)))).fillna(False)
    timeout = df["template"].cat.codes.map(dict(enumerate(tpl.str.contains(TIMEOUT, case=False)))).fillna(False)
    st = df["status_code"].astype("float")
    lab = df["label"].astype("float")
    return df.assign(_w=df["ts"].dt.floor(window), _warn=sev == 1, _err=sev >= 2, _fat=sev == 4,
                     _new=~df["template_id"].duplicated(), _restart=restart.astype(bool), _timeout=timeout.astype(bool),
                     _4xx=st.between(400, 499), _5xx=st >= 500, _lab=lab.notna(), _pos=lab == 1)


def _segments(ts: pd.Series) -> pd.Series:
    span = ts.iloc[-1] - ts.iloc[0]
    gap = max(pd.Timedelta("1h"), span * 0.05)
    return (ts.diff() > gap).cumsum()


def coverage(ts: pd.Series, idx: pd.DatetimeIndex, window: str) -> pd.Series:
    """Share (0..1) of each window that lies inside a capture segment [first event, last event]."""
    step = pd.Timedelta(window)
    ws = idx.to_numpy()
    we = (idx + step).to_numpy()
    cov = np.zeros(len(idx))
    for _, g in ts.groupby(_segments(ts).values):
        a, b = np.datetime64(g.iloc[0]), np.datetime64(g.iloc[-1])
        ov = (np.minimum(we, b) - np.maximum(ws, a)) / np.timedelta64(int(step.value), "ns")
        cov += np.clip(ov.astype(float), 0, None)
    return pd.Series(np.clip(cov, 0, 1), index=idx)


def window_index(ts: pd.Series, window: str) -> pd.DatetimeIndex:
    seg = _segments(ts)
    parts = [pd.date_range(g.iloc[0].floor(window), g.iloc[-1].floor(window), freq=window) for _, g in ts.groupby(seg.values)]
    idx = parts[0]
    for p in parts[1:]:
        idx = idx.append(p)
    return idx.unique().sort_values()


def _agg(d: pd.DataFrame, idx: pd.DatetimeIndex, window: str) -> pd.DataFrame:
    g = d.groupby("_w")
    out = pd.DataFrame({
        "n_events": g.size(), "n_warn": g["_warn"].sum(), "n_error": g["_err"].sum(), "n_fatal": g["_fat"].sum(),
        "n_templates": g["template_id"].nunique(), "n_new_templates": g["_new"].sum(), "n_hosts": g["host"].nunique(),
        "n_status_4xx": g["_4xx"].sum(), "n_status_5xx": g["_5xx"].sum(), "duration_max_s": g["duration_s"].max(),
        "n_labeled": g["_lab"].sum(), "f_n_restart": g["_restart"].sum(), "f_n_timeout": g["_timeout"].sum(),
        "f_n_label_pos": g["_pos"].sum(),
    })
    out["n_error_hosts"] = d[d["_err"]].groupby("_w")["host"].nunique().reindex(out.index).fillna(0)
    lat = d.dropna(subset=["latency_ms"]).groupby("_w")["latency_ms"]
    out["latency_p50_ms"] = lat.median().reindex(out.index)
    out["latency_p95_ms"] = lat.quantile(0.95).reindex(out.index)
    tc = d.groupby(["_w", "template_id"], observed=True).size()
    tc = tc[tc > 0].reset_index(name="c")
    tc["kv"] = '"' + tc["template_id"].astype(str) + '":' + tc["c"].astype(str)
    out["template_counts"] = ("{" + tc.groupby("_w")["kv"].agg(",".join) + "}").reindex(out.index)
    out = out.reindex(idx)
    ints = ["n_events", "n_warn", "n_error", "n_fatal", "n_templates", "n_new_templates", "n_hosts", "n_error_hosts",
            "n_status_4xx", "n_status_5xx", "n_labeled", "f_n_restart", "f_n_timeout", "f_n_label_pos"]
    out[ints] = out[ints].fillna(0).astype("int64")
    out["template_counts"] = out["template_counts"].fillna("{}")
    out["error_rate"] = np.where(out["n_events"] > 0, out["n_error"] / out["n_events"].clip(lower=1), 0.0)
    out["label"] = np.where(out["n_labeled"] > 0, (out["f_n_label_pos"] > 0).astype(float), np.nan)
    out.index.name = "window_start"
    out = out.reset_index()
    out["window_end"] = out["window_start"] + pd.Timedelta(window)
    return out


def build_windows(df: pd.DataFrame, dataset: str, window: str, top: int = 8, rack_scope: bool = False) -> pd.DataFrame:
    """df from prepare(). Returns the windows table (schema columns + f_ features)."""
    idx = window_index(df["ts"], window)
    frames = [_agg(df, idx, window).assign(scope="all", scope_value="ALL")]
    scopes = [("service", "service")] + ([("rack", "rack")] if rack_scope else [])
    for scope, col in scopes:
        for v in df[col].value_counts().head(top).index:
            frames.append(_agg(df[df[col] == v], idx, window).assign(scope=scope, scope_value=str(v)))
    out = pd.concat(frames, ignore_index=True)
    out["dataset"] = dataset
    out["f_coverage"] = out["window_start"].map(coverage(df["ts"], idx, window)).fillna(1.0).round(3)
    return out


def template_matrix(df: pd.DataFrame, idx: pd.DatetimeIndex, top_k: int = 50) -> pd.DataFrame:
    """windows x top templates (+ every WARN+ template) count matrix for Isolation Forest."""
    tid = df["template_id"].astype(str)
    keep = list(dict.fromkeys(list(tid.value_counts().head(top_k).index) + list(tid[df["severity"] >= 1].value_counts().index)))[:300]
    sub = df[tid.isin(keep)]
    return pd.crosstab(sub["_w"], sub["template_id"].astype(str)).reindex(idx, fill_value=0)
