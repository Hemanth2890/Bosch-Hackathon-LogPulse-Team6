"""Flagged windows + entity anomalies -> incidents -> `anomalies` table (schema.py).

False-alarm gate: a flagged window becomes an incident only if 2+ detectors agree, OR one
problem metric is extreme (|z| >= 2 x threshold), OR a never-seen ERROR+ template appears.
Consecutive incident windows merge (alert storms collapse into one incident). Evidence =
the highest-severity, rarest event of each distinct template in the span (event_ids).
"""
import json

import numpy as np
import pandas as pd

from backend.detection.severity_classifier import classify


def novelty(df: pd.DataFrame, win: pd.DataFrame, warmup: float = 0.2) -> pd.DataFrame:
    t0, t1 = df["ts"].iloc[0], df["ts"].iloc[-1]
    first = df[df["_new"] & (df["ts"] > t0 + (t1 - t0) * warmup) & (df["severity"] >= 1)]
    per = first.groupby("_w").agg(n=("template_id", "size"), mx=("severity", "max"))
    out = pd.DataFrame(index=win.index)
    out["novel_n"] = win["window_start"].map(per["n"]).fillna(0).astype(int).to_numpy()
    out["novel_max_sev"] = win["window_start"].map(per["mx"]).fillna(-1).astype(int).to_numpy()
    out["novelty_flag"] = out["novel_n"] > 0
    return out


def gate(w: pd.DataFrame) -> pd.Series:
    w["votes"] = w[["stat_flag", "if_flag", "novelty_flag"]].sum(axis=1)
    w["flag"] = w["votes"] >= 1
    return w["flag"] & ((w["votes"] >= 2) | w["stat_strong"] | (w["novel_max_sev"] >= 2))


def _evidence(lines: pd.DataFrame, k: int = 5) -> list[str]:
    if lines.empty:
        return []
    rar = lines["template_id"].map(lines["template_id"].value_counts()).astype(float)
    top = (lines.assign(_r=-rar.to_numpy()).sort_values(["severity", "_r"], ascending=False)
           .drop_duplicates("template_id").head(k))
    return top["event_id"].astype(str).tolist()


def window_incidents(df: pd.DataFrame, w: pd.DataFrame, window: str, gap_windows: int = 1) -> list[dict]:
    inc = w[w["incident"]].sort_values("window_start")
    if inc.empty:
        return []
    step = pd.Timedelta(window)
    ts = df["ts"].to_numpy()
    base_lat = w["latency_p95_ms"].median()
    starts = inc["window_start"].to_numpy()
    groups = np.split(inc.index.to_numpy(), np.flatnonzero(np.diff(starts) > np.timedelta64(int(step.value * (gap_windows + 1)), "ns")) + 1)
    out = []
    for gi in groups:
        g = w.loc[gi]
        start, end = g["window_start"].min(), g["window_start"].max() + step
        lines = df.iloc[np.searchsorted(ts, np.datetime64(start)):np.searchsorted(ts, np.datetime64(end))]
        reasons = sorted({r for rs in g["stat_reasons"] for r in rs})
        if g["if_flag"].any():
            reasons.append(f"Isolation Forest outlier (score {g['if_score'].max():.2f})")
        if g["novelty_flag"].any():
            reasons.append(f"{int(g['novel_n'].sum())} never-seen WARN+ template(s)")
        who = lines["entity_id"].astype(object).where(lines["entity_id"].notna(), lines["host"].astype(object))
        f = {"max_severity": int(lines["severity"].max()) if len(lines) else 0, "n_fatal": int(lines["_fat"].sum()),
             "n_error": int(lines["_err"].sum()), "n_hosts": int(who.nunique()), "n_services": int(lines["service"].nunique()),
             "votes": int(g["votes"].max()), "novel": bool(g["novelty_flag"].any()), "windows": len(g),
             "latency_p95_ms": None if g["latency_p95_ms"].isna().all() else float(g["latency_p95_ms"].max()),
             "baseline_latency_ms": None if pd.isna(base_lat) else float(base_lat)}
        sev = classify(f)
        out.append({"kind": "window", "scope": "all", "scope_value": "ALL", "start": start, "end": end,
                    "detector": "+".join(d for d, c in [("robust_z", "stat_flag"), ("iforest", "if_flag"), ("novelty", "novelty_flag")] if g[c].any()),
                    "signal": _signal(reasons), "score": float(g["stat_score"].max() / 7 * 0.5 + g["if_score"].max() * 0.5),
                    "reasons": reasons, "features": f, "evidence_event_ids": _evidence(lines),
                    "top_services": lines["service"].astype(str).value_counts().head(3).to_dict(),
                    "top_hosts": who.dropna().astype(str).value_counts().head(5).to_dict(),
                    "top_racks": lines["rack"].dropna().astype(str).value_counts().head(3).to_dict(), **sev})
    return out


def entity_incidents(hits: list[dict]) -> list[dict]:
    out = []
    for h in hits:
        f = {"max_severity": 0, "n_hosts": 1, "n_services": h["n_services"], "votes": 1, "duration_z": h["z"]}
        out.append({"kind": "entity", "scope": "entity", "scope_value": h["entity_id"], "start": h["start"], "end": h["end"],
                    "detector": "robust_z", "signal": f"duration:{h['kind']}", "score": min(1.0, h["z"] / 20),
                    "reasons": [h["explanation"]], "features": f, "evidence_event_ids": h["evidence_event_ids"],
                    "top_services": {}, "top_hosts": {h["entity_id"]: 1}, "top_racks": {}, **classify(f)})
    return out


def _signal(reasons: list[str]) -> str:
    for key, name in [("latency", "latency"), ("n_fatal", "fatal_events"), ("n_error", "error_events"),
                      ("error_rate", "error_rate"), ("timeout", "timeouts"), ("5xx", "http_5xx"),
                      ("new_templates", "new_template"), ("n_warn", "warnings"), ("n_events", "volume")]:
        if any(key in r for r in reasons):
            return name
    return "template_mix" if any("Isolation" in r for r in reasons) else "new_template"


def to_anomalies(incidents: list[dict], dataset: str) -> tuple[pd.DataFrame, list[dict]]:
    rank = {"High": 0, "Medium": 1, "Low": 2}
    incidents.sort(key=lambda i: (rank[i["severity"]], -i["points"], -i["score"]))
    rows = []
    for n, i in enumerate(incidents, 1):
        i["anomaly_id"] = f"{dataset.upper()}-A{n:05d}"
        rows.append({"anomaly_id": i["anomaly_id"], "dataset": dataset, "scope": i["scope"], "scope_value": i["scope_value"],
                     "start": pd.Timestamp(i["start"]), "end": pd.Timestamp(i["end"]), "detector": i["detector"],
                     "signal": i["signal"], "score": float(i["score"]), "severity": i["severity"],
                     "is_transient": i["features"].get("windows", 1) <= 1,
                     "evidence_event_ids": json.dumps(i["evidence_event_ids"]),
                     "explanation": (i["reasons"][0] if i["reasons"] else i["signal"])[:300]})
    return pd.DataFrame(rows), incidents
