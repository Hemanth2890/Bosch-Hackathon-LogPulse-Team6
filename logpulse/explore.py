"""Milestone 1 exploration: what is in this system's logs?"""
from __future__ import annotations

import pandas as pd


def _vc(s: pd.Series, n: int = 10) -> dict:
    return {str(k): int(v) for k, v in s.value_counts().head(n).items()}


def explore(df: pd.DataFrame, ingest_stats: dict, window: str) -> dict:
    t0, t1 = df["timestamp"].min(), df["timestamp"].max()
    per_win = df.groupby(df["timestamp"].dt.floor(window)).size()
    tmpl = (df.groupby("template_id")
            .agg(template=("template", "first"), count=("line_id", "size"), level=("level", "first"),
                 severity_class=("sev_class", lambda s: s.mode().iat[0]) if "sev_class" in df else ("level", "first"),
                 anomaly_rate=("label", "mean"))
            .sort_values("count", ascending=False))
    out = {
        "lines": int(len(df)),
        "parse": ingest_stats,
        "time_start": str(t0), "time_end": str(t1), "span": str(t1 - t0),
        "window": window,
        "lines_per_window": {"mean": round(float(per_win.mean()), 2), "max": int(per_win.max()),
                             "busiest_window": str(per_win.idxmax())},
        "services": {"count": int(df["service"].nunique()), "top": _vc(df["service"])},
        "components": {"count": int(df["component"].nunique()), "top": _vc(df["component"])},
        "native_levels": _vc(df["native_level"].fillna("(none)")),
        "levels": _vc(df["level"]),
        "templates": {"count": int(df["template_id"].nunique()),
                      "top": tmpl.head(10).reset_index().to_dict(orient="records")},
        "entities": {"count": int(df["entity"].nunique()), "coverage": round(float(df["entity"].notna().mean()), 3),
                     "top": _vc(df["entity"])},
        "labels": {"source": df["label_source"].iloc[0], "positive_lines": int(df["label"].sum()),
                   "positive_rate": round(float(df["label"].mean()), 4),
                   "alert_types": _vc(df["alert_type"].dropna())},
    }
    if "sev_class" in df:
        out["severity_classes"] = _vc(df["sev_class"])
        crit = tmpl[tmpl["severity_class"].isin(["CRITICAL", "ERROR"])]
        out["templates"]["critical_and_error"] = crit.head(10).reset_index().to_dict(orient="records")
    if df["latency_ms"].notna().any():
        lat = df["latency_ms"].dropna()
        out["latency_ms"] = {"n": int(len(lat)), "p50": round(float(lat.median()), 1),
                             "p95": round(float(lat.quantile(0.95)), 1), "max": round(float(lat.max()), 1)}
    if (df["label_source"] == "gold").any() and df["native_level"].notna().any():
        ct = pd.crosstab(df["native_level"], df["label"]).rename(columns={0: "normal", 1: "anomaly"})
        out["native_level_vs_label"] = {str(k): {c: int(v) for c, v in r.items()} for k, r in ct.iterrows()}
    return out
