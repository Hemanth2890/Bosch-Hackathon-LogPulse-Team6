"""Collapse flagged windows into incidents and attach evidence.

One fault often fires thousands of near-identical lines (an alert storm). Consecutive
flagged windows become one incident; its evidence is the highest-scoring line of each
distinct template, so the on-call engineer reads 5 lines, not 5,000.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .severity import incident_severity


def _evidence(lines: pd.DataFrame, k: int) -> list[dict]:
    top = (lines.sort_values(["ev_score", "timestamp"], ascending=[False, True])
           .drop_duplicates("template_id").head(k))
    return [{
        "timestamp": str(r.timestamp), "line_id": int(r.line_id), "level": r.level,
        "service": r.service, "entity": None if pd.isna(r.entity) else str(r.entity),
        "template": r.template, "raw": str(r.raw)[:400], "score": round(float(r.ev_score), 3),
    } for r in top.itertuples()]


def _top_templates(lines: pd.DataFrame, global_counts: pd.Series, n_all: int, k: int = 5) -> list[dict]:
    c = lines["template_id"].value_counts()
    n = len(lines)
    rows = []
    for tid, cnt in c.items():
        lift = (cnt / n) / (global_counts[tid] / n_all)
        rows.append((tid, cnt, lift))
    rows.sort(key=lambda r: (r[2] * np.log1p(r[1])), reverse=True)
    tmpl = lines.drop_duplicates("template_id").set_index("template_id")
    return [{"template_id": int(t), "template": tmpl.at[t, "template"], "count": int(cnt),
             "lift_vs_overall": round(float(lift), 2), "level": tmpl.at[t, "level"]} for t, cnt, lift in rows[:k]]


def _risk(votes: int, err_lines: int, recurring: bool) -> str:
    if recurring:
        return "Low"
    if votes >= 2 and err_lines > 0 or votes >= 3:
        return "High"
    if votes >= 2 or err_lines > 0:
        return "Medium"
    return "Low"


def build_incidents(df: pd.DataFrame, wins: pd.DataFrame, window: str, line_score: pd.Series,
                    gap_windows: int = 1, max_evidence: int = 6) -> list[dict]:
    flagged = wins[wins["flag"]].sort_values("window_start")
    if flagged.empty:
        return []
    w = pd.Timedelta(window)
    df = df.assign(ev_score=line_score.values)
    global_counts = df["template_id"].value_counts()
    n_all = len(df)
    lat_base = wins["p95_latency_ms"].median()

    groups, cur = [], [flagged.index[0]]
    for prev, nxt in zip(flagged.index[:-1], flagged.index[1:]):
        if flagged.at[nxt, "window_start"] - flagged.at[prev, "window_start"] <= w * (gap_windows + 1):
            cur.append(nxt)
        else:
            groups.append(cur)
            cur = [nxt]
    groups.append(cur)

    incidents = []
    sys_name = df["system"].iloc[0]
    for gi in groups:
        g = wins.loc[gi]
        start, end = g["window_start"].min(), g["window_start"].max() + w
        lines = df[(df["timestamp"] >= start) & (df["timestamp"] < end)]
        if lines.empty:
            # e.g. a volume *drop* to zero: keep it, it can mean a service went silent
            lines = df.iloc[0:0]
        reasons = sorted({r for rs in g["stat_reasons"] for r in rs})
        if g["if_flag"].any():
            reasons.append(f"Isolation Forest outlier (max score {g['if_score'].max():.2f})")
        novel = sorted({t for ts in g["novel_templates"] for t in ts})
        if novel:
            reasons.append(f"{len(novel)} never-seen-before WARN+ template(s)")
        err_lines = int((lines["severity"] >= 2).sum())
        n_tmpl = int(lines["template_id"].nunique())
        recurring = bool(g["recurring"].all())
        inc = {
            "system": sys_name,
            "start": str(start), "end": str(end),
            "duration": str(end - start), "windows": int(len(g)),
            "peak_window": str(g.loc[g["score"].idxmax(), "window_start"]),
            "score": round(float(g["score"].max()), 3),
            "votes": int(g["votes"].max()),
            "detectors": sorted({d for d, col in [("statistical", "stat_flag"), ("isolation_forest", "if_flag"),
                                                  ("novelty", "novelty_flag")] if g[col].any()}),
            "reasons": reasons,
            "lines": int(len(lines)), "error_lines": err_lines,
            "warn_lines": int((lines["severity"] == 1).sum()),
            "distinct_templates": n_tmpl,
            "storm": bool(len(lines) >= 20 and n_tmpl and len(lines) / n_tmpl >= 10),
            "recurring": recurring,
            "max_error_rate": round(float(g["error_rate"].max()), 3),
            "p95_latency_ms": None if g["p95_latency_ms"].isna().all() else round(float(g["p95_latency_ms"].max()), 1),
            "baseline_p95_latency_ms": None if pd.isna(lat_base) else round(float(lat_base), 1),
            "top_services": lines["service"].value_counts().head(3).to_dict(),
            "top_entities": lines["entity"].value_counts().head(5).to_dict(),
            "top_entity_groups": lines["entity_group"].value_counts().head(3).to_dict(),
            "top_templates": _top_templates(lines, global_counts, n_all) if len(lines) else [],
            "novel_templates": novel[:5],
            "labeled_anomaly_lines": int(lines["label"].sum()),
            "alert_types": lines["alert_type"].value_counts().head(5).to_dict(),
            "evidence": _evidence(lines, max_evidence) if len(lines) else [],
        }
        if "sev_pred" in lines:
            inc["critical_lines"] = int((lines["sev_pred"] == 3).sum())
            inc["severity_mix"] = lines["sev_class"].value_counts().to_dict()
            inc.update(incident_severity(inc, lines))
            inc["risk"] = {"SEV1": "High", "SEV2": "High", "SEV3": "Medium", "SEV4": "Low"}[inc["severity"]]
        else:
            inc["risk"] = _risk(inc["votes"], err_lines, recurring)
        incidents.append(inc)

    risk_rank = {"High": 0, "Medium": 1, "Low": 2}
    incidents.sort(key=lambda i: (i.get("severity", "SEV9"), -i.get("severity_points", 0),
                                  risk_rank[i["risk"]], -i["score"], -i["error_lines"]))
    for n, inc in enumerate(incidents, 1):
        inc["id"] = f"{sys_name.upper()}-INC-{n:03d}"
        inc["rank"] = n
    return incidents
