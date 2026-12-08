"""Incident Prediction Agent (backend/prediction/) -> agent report.

Reads data/processed/<ds>/: prediction_report.json, predictions.parquet, incidents.parquet (labels: scoring
and chart markers only).
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from integration.reports.common import Ctx, as_list, iso, pick_freq
from integration.reports.contract import check, col, kpi, test

OUTPUTS = ("prediction_report.json",)
MAX_EPISODES = 600


def _episodes(p: pd.DataFrame, gap: pd.Timedelta) -> pd.DataFrame:
    """Consecutive High-risk windows of one scope -> one episode."""
    p = p.sort_values(["scope", "scope_value", "as_of"])
    key = p["scope"] + ":" + p["scope_value"].astype(str)
    new = (key != key.shift()) | (p["as_of"].diff() > gap)
    p = p.assign(_ep=new.cumsum(), _key=key)
    peak = p.loc[p.groupby("_ep")["risk_score"].idxmax()].set_index("_ep")
    g = p.groupby("_ep")
    return pd.DataFrame({"key": g["_key"].first(), "scope": g["scope"].first(), "scope_value": g["scope_value"].first(),
                         "start": g["as_of"].min(), "end": g["as_of"].max(), "windows": g.size(),
                         "peak": g["risk_score"].max(), "peak_at": peak["as_of"], "factors": peak["top_factors"],
                         "evidence": peak["evidence_event_ids"]})


def build(ctx: Ctx) -> dict:
    rep = ctx.json("prediction_report.json", {})
    m, b = rep.get("test_metrics", {}) or {}, rep.get("test_baselines", {}) or {}
    status = rep.get("status", "")
    chance = b.get("chance_pr_auc (= positive rate)")
    comp = b.get("component_base_rate_pr_auc")
    split = rep.get("split", {}) or {}

    kpis = [kpi("Windows scored", rep.get("rows")), kpi("Horizon", f"{rep.get('horizon_minutes', '?')} min", "text"),
            kpi("Failures warned", m.get("matched_incidents"), hint="test period"),
            kpi("Median lead", m.get("median_lead_time_minutes"), "minutes"),
            kpi("False alarms / day", m.get("false_alarms_per_day"), "number")]

    tests = []
    scorable = status == "SUCCESS" and m.get("pr_auc") is not None
    if status == "SUCCESS" and not scorable:
        tests.append(test("scorable", "Scored on held-out failures", "Does the test period contain labelled failures to predict?",
                          None, note="the test period holds no labelled failures, so prediction skill cannot be measured"))
    elif status == "SUCCESS":
        best = max([v for v in (chance, comp, b.get("now_error_ratio_pr_auc"), b.get("now_anomaly_pr_auc"))
                    if v is not None], default=None)
        tests += [
            test("pr_auc_chance", "Beats chance (PR-AUC)", "Does the risk score rank windows before failures above others?",
                 m.get("pr_auc"), chance, "chance (= share of positive windows)", "number"),
            test("pr_auc_component", "Beats 'this part often fails'",
                 "Is it better than ranking components by how often they failed in training?",
                 m.get("pr_auc"), comp, "component base rate", "number"),
            test("pr_auc_best", "Beats the best simple baseline",
                 "Is it better than every simple rule (chance, component base rate, current error ratio, current anomaly)?",
                 m.get("pr_auc"), best, "best baseline", "number"),
            test("roc_auc", "Separates risky from safe (ROC-AUC)", "How well does the score separate the two classes?",
                 m.get("roc_auc"), 0.5, "coin flip", "number"),
            test("recall", "Failures warned about", "What share of test-period failures had a High alert before them?",
                 m.get("recall"), None),
            test("precision", "High alerts followed by a failure", "Of the High alerts, how many came before a failure?",
                 m.get("precision"), rep.get("positive_rate"), "random window", "pct"),
        ]
        ttf = rep.get("time_to_failure") or {}
        if ttf.get("n"):
            tests.append(test("ttf", "Time to failure", "How far off is the estimated time until the failure (median error)?",
                              ttf.get("median_abs_error_s"), ttf.get("baseline_half_horizon_error_s"),
                              "always guess half the horizon", "seconds", higher_is_better=False, n=ttf.get("n"),
                              note=None if ttf.get("claimed") else "withheld from the predictions: not 10% better than the guess"))
    else:
        tests.append(test("trained", "Model trained and scored", "Could the agent train and score on held-out data?",
                          None, note=rep.get("reason") or status))

    checks = []
    if split:
        try:
            order = pd.Timestamp(split["train_validation"]) < pd.Timestamp(split["validation_test"])
        except (KeyError, ValueError):
            order = None
        checks.append(check("Chronological train / validation / test split", order,
                            f"train before {str(split.get('train_validation'))[:16]}, test from "
                            f"{str(split.get('validation_test'))[:16]}, embargo {split.get('embargo_minutes')} min"))
    if status:
        checks.append(check("Scored on held-out test period", scorable,
                            "PR-AUC computed on the test period" if scorable else
                            (rep.get("reason") or "no labelled failures in the test period"), warn_only=True))
    if status == "SUCCESS":
        checks.append(check("Only post-training windows published", True, rep.get("note", "")))

    visuals, findings, notes = [], None, []
    if m.get("pr_auc") is not None:
        rows = [{"label": "Prediction agent", "value": m.get("pr_auc"), "tone": "accent"}]
        for name, key in (("Chance", "chance_pr_auc (= positive rate)"), ("Component base rate", "component_base_rate_pr_auc"),
                          ("Current error ratio", "now_error_ratio_pr_auc"), ("Current anomaly", "now_anomaly_pr_auc")):
            if b.get(key) is not None:
                rows.append({"label": name, "value": b[key], "tone": "muted"})
        visuals.append({"kind": "bars", "id": "pr_auc_vs_baselines", "title": "PR-AUC vs baselines (test period)",
                        "subtitle": "Higher is better; baselines are simple rules any team could use", "format": "number",
                        "rows": rows})

    p = ctx.table("predictions.parquet")
    if p is not None and len(p):
        thr, med = rep.get("threshold"), rep.get("medium_threshold")
        allp = p[p["scope"] == "all"]
        if len(allp):
            freq = pick_freq(allp["as_of"].min(), allp["as_of"].max())
            s = allp.set_index("as_of")["risk_score"].resample(freq).max().dropna().reset_index()
            pts = [{"t": iso(t), "risk": round(float(v), 4)} for t, v in zip(s["as_of"], s["risk_score"])]
            markers = []
            inc = ctx.table("incidents.parquet")
            if inc is not None:
                lo, hi = allp["as_of"].min(), allp["as_of"].max()
                for r in inc[(inc["start"] >= lo) & (inc["start"] <= hi)].itertuples():
                    markers.append({"t": iso(r.start), "label": f"{r.incident_id} ({r.label_type})", "tone": "incident"})
            bands = []
            if split.get("validation_test"):
                bands.append({"from": iso(allp["as_of"].min()), "to": iso(split["validation_test"]),
                              "label": "validation (chose the threshold)"})
            visuals.insert(0, {"kind": "timeseries", "id": "risk", "title": "Predicted risk, whole system",
                               "subtitle": f"Highest risk score per {freq} after training; red ticks are labelled failures",
                               "points": pts, "series": [{"key": "risk", "label": "Risk score", "style": "line",
                                                          "axis": "left", "format": "pct"}],
                               "markers": markers[:600], "bands": bands,
                               "thresholds": [t for t in ({"value": thr, "label": "High", "axis": "left"},
                                                          {"value": med, "label": "Medium", "axis": "left"}) if t["value"]]})

        lv = p["risk_level"].value_counts()
        visuals.append({"kind": "bars", "id": "levels", "title": "Risk levels published",
                        "subtitle": "Windows per risk level after the training period", "format": "int",
                        "rows": [{"label": k, "value": int(lv.get(k, 0)), "tone": k.lower()} for k in ("High", "Medium", "Low")]})

        hi = p[p["risk_level"] == "High"]
        if len(hi):
            counts: dict[str, int] = {}
            for f in hi["top_factors"].sample(min(len(hi), 20000), random_state=0):
                for x in as_list(f)[:1]:
                    name = x.get("feature", "?") if isinstance(x, dict) else str(x)
                    name = "component identity" if name.startswith("component_") else name
                    counts[name] = counts.get(name, 0) + 1
            tot = sum(counts.values()) or 1
            top = sorted(counts.items(), key=lambda kv: -kv[1])[:8]
            visuals.append({"kind": "bars", "id": "drivers", "title": "What drives High risk",
                            "subtitle": "Top factor behind High-risk windows (share of windows)", "format": "pct",
                            "rows": [{"label": k, "value": v / tot} for k, v in top]})
            if top and top[0][0] == "component identity" and top[0][1] / tot > 0.5:
                notes.append("Most High-risk windows are High mainly because of WHICH component they are, not what "
                             "its logs show. That is why the model only just beats the component base rate.")

            gap = pd.Timedelta(minutes=10)
            eps = _episodes(hi, gap)
            inc = ctx.table("incidents.parquet")
            horizon = pd.Timedelta(minutes=int(rep.get("horizon_minutes") or 30))
            followed = []
            for e in eps.itertuples():
                hit = None
                if inc is not None and len(inc):
                    m_ = inc[(inc["start"] > e.start) & (inc["start"] <= e.end + horizon)]
                    if e.scope != "all" and len(m_):
                        if e.scope == "service":
                            m_ = m_[m_["services"].map(lambda v: e.scope_value in as_list(v))]
                        elif e.scope == "rack":
                            m_ = m_[m_["hosts"].map(lambda v: any(str(h).startswith(f"{e.scope_value}-") for h in as_list(v)))]
                    hit = m_["incident_id"].iloc[0] if len(m_) else None
                followed.append(hit)
            eps["followed_by"] = followed
            eps = eps.sort_values("peak", ascending=False).head(MAX_EPISODES).sort_values("start", ascending=False)
            rows = []
            for i, e in enumerate(eps.itertuples()):
                factors = [x for x in as_list(e.factors) if isinstance(x, dict)]
                rows.append({"id": f"{ctx.dataset.upper()}-R{i + 1:04d}", "level": "High",
                             "where": "whole system" if e.scope == "all" else f"{e.scope}: {e.scope_value}",
                             "start": iso(e.start), "end": iso(e.end), "windows": int(e.windows),
                             "peak": round(float(e.peak), 4), "peak_at": iso(e.peak_at),
                             "drivers": ", ".join(("component" if str(f.get("feature", "")).startswith("component_")
                                                   else str(f.get("feature"))) for f in factors),
                             "factors": factors, "followed_by": e.followed_by or "none in horizon",
                             "outcome": "failure followed" if e.followed_by else "no failure followed",
                             "evidence": ctx.cite(e.evidence)})
            findings = {"title": "High-risk episodes", "count": len(rows), "id_key": "id", "title_key": "where",
                        "evidence_key": "evidence",
                        "columns": [col("id", "Episode", "mono", 120), col("start", "From", "datetime", 150),
                                    col("where", "Where", "text", 180), col("peak", "Peak risk", "pct", 96),
                                    col("drivers", "Top drivers", "mono"), col("outcome", "Outcome", "outcome", 150)],
                        "fields": [col("end", "Until", "datetime"), col("windows", "Windows", "int"),
                                   col("peak_at", "Peak at", "datetime"), col("followed_by", "Labelled failure", "mono"),
                                   col("factors", "Factors at peak", "factors")],
                        "rows": rows}
            if len(_episodes(hi, gap)) > MAX_EPISODES:
                notes.append(f"Showing the {MAX_EPISODES} episodes with the highest peak risk.")
    if rep.get("positive_rate") is not None and status != "SUCCESS":
        notes.append(rep.get("reason") or "The model could not be scored on this dataset.")
    elif status == "SUCCESS" and m.get("pr_auc") is None:
        notes.append("The test period holds no labelled failures, so prediction cannot be scored on this dataset.")
    ttf = rep.get("time_to_failure") or {}
    if ttf.get("n") and not ttf.get("claimed"):
        notes.append(f"Time to failure is withheld: the estimate's median error ({ttf['median_abs_error_s']:.0f} s) is not "
                     f"10% better than always guessing half the horizon ({ttf['baseline_half_horizon_error_s']:.0f} s).")
    elif all(pd.isna(x) for x in (p["time_to_failure_s"].head(1000) if p is not None and "time_to_failure_s" in p else [np.nan])):
        notes.append("Time to failure is not estimated (column empty).")
    return {"seconds": rep.get("seconds"), "ran_at": ctx.mtime(*OUTPUTS), "kpis": kpis, "tests": tests,
            "checks": checks, "visuals": visuals, "notes": notes, "findings": findings}
