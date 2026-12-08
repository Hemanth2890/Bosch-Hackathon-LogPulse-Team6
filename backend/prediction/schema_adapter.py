"""Schema adapter for the Incident Prediction Agent: team schema tables in, schema `predictions` out.

    python -m backend.prediction.schema_adapter openstack bgl

The agent's own code (label_builder, prediction_features, temporal_split, risk_model, prediction_evaluator)
is used unchanged; this file only translates between its column names and schema.py.

IN   data/processed/<ds>/windows.parquet    -> its "signals", one row per (scope, scope_value, window)
         component        = "<scope>:<scope_value>"        (all:ALL, service:KERNEL, rack:R30 ...)
         log_count        = n_events          error_count   = n_error       warning_count = n_warn
         error_ratio      = error_rate        rare_template_count = n_new_templates
         anomaly_score    = 1 if an anomaly of that scope (or of the whole system) covers the window, else 0
                            (presence only: an anomaly's severity is decided over its whole span, i.e. later)
         persistence      = consecutive windows so far with anomaly_score 1
     data/processed/<ds>/anomalies.parquet  -> anomaly_score, persistence, evidence_event_ids
     data/processed/<ds>/incidents.parquet  -> its incidents: start_time = start, components = all:ALL +
                            service:<s> for its services + rack:<R..> for its hosts' racks
OUT  data/processed/<ds>/predictions.parquet  schema `predictions`, ONLY for windows after the training period
                            (+ embargo): the model never saw them. Training-period rows are not written.
         as_of = window_end, horizon_s = horizon, risk_score = the model's probability
         risk_level  High   = at/above the alert threshold the agent chose on validation data
                     Medium = below it but in the top 10% of validation risk scores (the model's scores are
                              not calibrated: class_weight="balanced" inflates them, so a fixed 0.30 band would
                              mark ~40% of all windows Medium)
                     Low    = otherwise
         time_to_failure_s = for Medium / High rows only: the median time from alert to incident start among
                     validation rows of that level that were followed by an incident (null for Low)
         top_factors = the 3 features pushing the risk up most (logistic-regression coefficient x scaled value)
     data/processed/<ds>/prediction_report.json   the agent's metrics on its test period + baselines
     data/processed/<ds>/prediction_model.joblib  the fitted model

Settings: configs/prediction.yaml. Rules and definition of done: playbooks/prediction.md (checked by
backend/prediction/playbook.py and written into prediction_report.json -> definition_of_done).

Why per-component labelling: the agent's label builder updates one row at a time over the whole table,
which is hours on BGL's 1M windows; called once per component it gives the same labels in seconds.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import time

import numpy as np
import pandas as pd

import yaml

from backend.config import OUT, ROOT, schema
from backend.done import summary as done_summary
from backend.prediction.label_builder import build_incident_labels
from backend.prediction.playbook import definition_of_done
from backend.prediction.prediction_evaluator import evaluate_predictions
from backend.prediction.prediction_features import CATEGORICAL_FEATURES, NUMERIC_FEATURES, build_prediction_features
from backend.prediction.risk_model import RiskModel
from backend.prediction.temporal_split import temporal_split

SETTINGS = yaml.safe_load((ROOT / "configs" / "prediction.yaml").read_text(encoding="utf-8"))["defaults"]
HORIZON_MIN = SETTINGS["horizon_minutes"]
MEDIUM_TOP = SETTINGS["medium_top"]          # Medium = top 10% of validation scores (below the High threshold)
MAX_EVIDENCE = SETTINGS["max_evidence"]


# ---------------------------------------------------------------- schema -> agent
def _rack(host: str) -> str | None:
    h = str(host)
    return h.split("-")[0] if h.startswith("R") and "-" in h else None


def to_signals(windows: pd.DataFrame, anoms: pd.DataFrame | None) -> tuple[pd.DataFrame, dict]:
    """Schema windows (+ anomalies) -> the agent's signals; also {row index: evidence ids}."""
    w = windows.sort_values(["scope", "scope_value", "window_end"]).reset_index(drop=True)
    sig = pd.DataFrame({
        "window_end": w["window_end"], "dataset": w["dataset"],
        "component": w["scope"].astype(str) + ":" + w["scope_value"].astype(str),
        "log_count": w["n_events"].astype(float), "error_count": w["n_error"].astype(float),
        "warning_count": w["n_warn"].astype(float), "error_ratio": w["error_rate"].astype(float),
        "rare_template_count": w["n_new_templates"].astype(float), "anomaly_score": 0.0})
    evidence: dict = {}
    if anoms is not None and len(anoms):
        ws, we = w["window_start"].to_numpy(), w["window_end"].to_numpy()
        for a in anoms.itertuples():
            hit = (ws < np.datetime64(a.end)) & (we > np.datetime64(a.start))
            if a.scope != "all":
                hit &= (w["scope"].to_numpy() == a.scope) & (w["scope_value"].astype(str).to_numpy() == str(a.scope_value))
            idx = np.flatnonzero(hit)
            sig.loc[idx, "anomaly_score"] = 1.0
            ids = json.loads(a.evidence_event_ids or "[]")
            for i in idx:
                evidence.setdefault(int(i), []).extend(ids)
    run = sig.groupby("component")["anomaly_score"].transform(
        lambda s: s.groupby((s == 0).cumsum()).cumsum())          # consecutive anomalous windows so far
    sig["persistence"] = run.astype(float)
    return sig, evidence


def to_incidents(incidents: pd.DataFrame, components: set[str]) -> pd.DataFrame:
    """Schema incidents -> the agent's incidents (start_time, components), naming components like to_signals."""
    rows = []
    for r in incidents.itertuples():
        comps = ["all:ALL"] + [f"service:{s}" for s in json.loads(r.services or "[]")]
        hosts = json.loads(r.hosts) if isinstance(r.hosts, str) and r.hosts else []
        comps += [f"rack:{k}" for k in dict.fromkeys(_rack(h) for h in hosts) if k]
        rows.append({"incident_id": r.incident_id, "dataset": r.dataset, "start_time": r.start, "end_time": r.end,
                     "components": [c for c in comps if c in components]})
    return pd.DataFrame(rows)


# Past-only context the agent's per-window features miss: how recently / often this component failed BEFORE
# the window (past incidents are known to an operator at that time), and the last hour / day of errors.
HISTORY_FEATURES = ["log_hours_since_incident", "incidents_24h", "incidents_7d",
                    "errors_1h", "anomalies_1h", "new_templates_1h", "errors_24h"]
_PER_DAY = 24 * 60 // 5          # 5-minute windows


def _naive(ts) -> pd.Timestamp:
    ts = pd.Timestamp(ts)
    return ts.tz_convert(None) if ts.tzinfo else ts


def add_history_features(rows: pd.DataFrame, incidents: pd.DataFrame) -> pd.DataFrame:
    """Adds HISTORY_FEATURES. Only incident STARTS strictly before window_end are counted, so nothing from the
    label's future (an incident starting after window_end) can leak in. Rolling sums exclude the current window."""
    rows = rows.sort_values(["component", "window_end"]).reset_index(drop=True)
    t = pd.to_datetime(rows["window_end"])
    t = (t.dt.tz_convert(None) if t.dt.tz is not None else t).to_numpy()
    comp = rows["component"].to_numpy()
    cap = 24 * 30.0
    hours, n24, n7 = np.full(len(rows), cap), np.zeros(len(rows)), np.zeros(len(rows))
    starts: dict[str, list] = {}
    for r in incidents.itertuples():
        for c in r.components:
            starts.setdefault(c, []).append(_naive(r.start_time))
    for c, st in starts.items():
        idx = np.flatnonzero(comp == c)
        if not len(idx):
            continue
        st = np.sort(np.array(st, dtype="datetime64[ns]"))
        j = np.searchsorted(st, t[idx], side="left")          # incidents that started strictly before t
        ok = j > 0
        hours[idx[ok]] = np.minimum((t[idx[ok]] - st[j[ok] - 1]) / np.timedelta64(1, "h"), cap)
        n24[idx] = j - np.searchsorted(st, t[idx] - np.timedelta64(24, "h"), side="left")
        n7[idx] = j - np.searchsorted(st, t[idx] - np.timedelta64(7, "D"), side="left")
    rows["log_hours_since_incident"], rows["incidents_24h"], rows["incidents_7d"] = np.log1p(hours), n24, n7
    g = rows.groupby("component", sort=False)
    for name, col, w in (("errors_1h", "error_count", 12), ("anomalies_1h", "anomaly_score", 12),
                         ("new_templates_1h", "rare_template_count", 12), ("errors_24h", "error_count", _PER_DAY)):
        rows[name] = g[col].transform(lambda s: s.shift(1).rolling(w, min_periods=1).sum()).fillna(0.0)
    return rows


def label(features: pd.DataFrame, incidents: pd.DataFrame, coverage_end) -> pd.DataFrame:
    parts = [build_incident_labels(g, incidents, HORIZON_MIN, coverage_end)
             for _, g in features.groupby("component", sort=True)]
    return pd.concat(parts, ignore_index=True)


# ---------------------------------------------------------------- agent -> schema
def top_factors(model: RiskModel, rows: pd.DataFrame, k: int = 3) -> list[str]:
    pre, clf = model.pipeline.named_steps["preprocessing"], model.pipeline.named_steps["classifier"]
    x = pre.transform(rows[model.numeric + model.categorical])
    x = x.toarray() if hasattr(x, "toarray") else np.asarray(x)
    contrib = x * clf.coef_[0]
    names = [n.split("__", 1)[-1] for n in pre.get_feature_names_out()]
    out = []
    for i in range(len(rows)):
        top = np.argsort(-contrib[i])[:k]
        out.append(json.dumps([{"feature": names[j], "value": _raw(rows.iloc[i], names[j], model.numeric),
                                "contribution": round(float(contrib[i, j]), 3)} for j in top if contrib[i, j] > 0]))
    return out


def _raw(row, name, numeric=NUMERIC_FEATURES):
    if name in numeric:
        v = row[name]
        return None if pd.isna(v) else round(float(v), 4)
    return name


def level(score: np.ndarray, threshold: float, medium: float) -> np.ndarray:
    return np.where(score >= threshold, "High", np.where(score >= medium, "Medium", "Low"))


def seconds_to_next_incident(rows: pd.DataFrame, incidents: pd.DataFrame) -> np.ndarray:
    """Seconds from each row's window_end to the next incident start on its component (NaN if none)."""
    out = np.full(len(rows), np.nan)
    if incidents is None or not len(incidents):
        return out
    starts: dict[str, np.ndarray] = {}
    for r in incidents.itertuples():
        for c in r.components:
            starts.setdefault(c, []).append(pd.Timestamp(r.start_time).tz_localize(None) if pd.Timestamp(r.start_time).tzinfo is None
                                          else pd.Timestamp(r.start_time).tz_convert(None))
    t = pd.to_datetime(rows["window_end"])
    t = (t.dt.tz_convert(None) if t.dt.tz is not None else t).to_numpy()
    comp = rows["component"].to_numpy()
    for c, st in starts.items():
        st = np.sort(np.array(st, dtype="datetime64[ns]"))
        idx = np.flatnonzero(comp == c)
        if not len(idx):
            continue
        j = np.searchsorted(st, t[idx], side="right")
        ok = j < len(st)
        out[idx[ok]] = (st[j[ok]] - t[idx[ok]]) / np.timedelta64(1, "s")
    return out


def ttf_estimates(levels: np.ndarray, target: np.ndarray, ttf: np.ndarray) -> dict:
    """Median seconds to the incident, per risk level, among rows that WERE followed by an incident."""
    est = {}
    for lv in ("High", "Medium"):
        m = (levels == lv) & (target == 1) & ~np.isnan(ttf)
        if m.any():
            est[lv] = float(np.median(ttf[m]))
    pos = (target == 1) & ~np.isnan(ttf)
    fallback = float(np.median(ttf[pos])) if pos.any() else HORIZON_MIN * 60 / 2
    return {lv: est.get(lv, fallback) for lv in ("High", "Medium")}


def ttf_check(levels: np.ndarray, target: np.ndarray, ttf: np.ndarray, est: dict) -> dict:
    """On test rows that were followed by an incident: error of the estimate vs guessing half the horizon."""
    m = np.isin(levels, ["High", "Medium"]) & (target == 1) & ~np.isnan(ttf)
    if not m.any():
        return {"n": 0, "note": "no Medium/High test row was followed by an incident"}
    guess = np.array([est[lv] for lv in levels[m]])
    half = HORIZON_MIN * 60 / 2
    return {"n": int(m.sum()), "median_abs_error_s": round(float(np.median(np.abs(guess - ttf[m]))), 1),
            "baseline_half_horizon_error_s": round(float(np.median(np.abs(half - ttf[m]))), 1),
            "actual_median_s": round(float(np.median(ttf[m])), 1), "estimate_s": {k: round(v, 1) for k, v in est.items()}}


def to_predictions(rows: pd.DataFrame, model: RiskModel, evidence: dict, ds: str, model_name: str,
                   medium: float, ttf_est: dict | None = None) -> pd.DataFrame:
    scope = rows["component"].str.split(":", n=1)
    ev = [json.dumps(list(dict.fromkeys(evidence.get(int(i), [])))[:MAX_EVIDENCE]) if evidence.get(int(i)) else None
          for i in rows["_sig_row"]]
    return pd.DataFrame({
        "dataset": ds, "scope": scope.str[0], "scope_value": scope.str[1],
        "as_of": pd.to_datetime(rows["window_end"]).dt.tz_localize(None), "horizon_s": HORIZON_MIN * 60,
        "risk_score": rows["risk_probability"].astype(float), "risk_level": level(rows["risk_probability"].to_numpy(), model.threshold, medium),
        "time_to_failure_s": [(ttf_est or {}).get(lv, np.nan) for lv in level(rows["risk_probability"].to_numpy(), model.threshold, medium)],
        "model": model_name, "top_factors": top_factors(model, rows),
        "evidence_event_ids": ev})


# ---------------------------------------------------------------- run
def _pr_auc(y, s) -> float | None:
    from sklearn.metrics import average_precision_score
    return round(float(average_precision_score(y, s)), 3) if len(set(y)) == 2 else None


def run(dataset: str, out_dir=None) -> dict:
    t0 = time.time()
    out = out_dir or OUT / dataset
    windows = pd.read_parquet(out / "windows.parquet")
    anoms = pd.read_parquet(out / "anomalies.parquet") if (out / "anomalies.parquet").exists() else None
    if not (out / "incidents.parquet").exists():
        return {"dataset": dataset, "status": "SKIPPED", "reason": "no incidents.parquet: nothing to learn from"}
    sig, evidence = to_signals(windows, anoms)
    sig["_sig_row"] = np.arange(len(sig))
    incs = to_incidents(pd.read_parquet(out / "incidents.parquet"), set(sig["component"]))
    feats = build_prediction_features(sig)                               # agent code, unchanged
    labelled = label(feats, incs, windows["window_end"].max())
    if SETTINGS.get("history_features", True):
        labelled = add_history_features(labelled, incs)
    features = NUMERIC_FEATURES + (HISTORY_FEATURES if SETTINGS.get("history_features", True) else [])
    report = {"dataset": dataset, "horizon_minutes": HORIZON_MIN, "rows": len(labelled),
              "positive_rate": round(float(labelled["target_incident"].mean()), 4), "incidents": len(incs)}
    try:
        split = temporal_split(labelled, "window_end", HORIZON_MIN,         # agent code, unchanged
                               SETTINGS["train_fraction"], SETTINGS["validation_fraction"])
        model = RiskModel(features).fit(split["train"], split["validation"])
    except ValueError as e:
        report.update(status="NOT_TRAINED", reason=str(e))
        dod = definition_of_done(report, SETTINGS)
        report["definition_of_done"] = {"summary": done_summary(dod), "checks": dod}
        (out / "prediction_report.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
        return report
    test = split["test"]
    metrics, scored = evaluate_predictions(test, model.predict(test), incs, model.threshold, HORIZON_MIN)
    y = test["target_incident"].astype(int).to_numpy()
    prior = test["component"].map(split["train"].groupby("component")["target_incident"].mean()).fillna(0)
    baselines = {"chance_pr_auc (= positive rate)": round(float(y.mean()), 4),
                 "component_base_rate_pr_auc": _pr_auc(y, prior),       # "this component often has incidents"
                 "now_error_ratio_pr_auc": _pr_auc(y, test["error_ratio"].fillna(0)),
                 "now_anomaly_pr_auc": _pr_auc(y, test["anomaly_score"].fillna(0) + test["persistence"].fillna(0) / 1e3)}
    model.save(str(out / "prediction_model.joblib"))

    after = labelled[labelled["window_end"] >= split["boundaries"]["train_validation"] + pd.Timedelta(minutes=HORIZON_MIN)].copy()
    after["risk_probability"] = model.predict(after)
    name = (f"IncidentPredictionAgent logistic_regression (trained before "
            f"{str(split['boundaries']['train_validation'])[:16]}, alert threshold {model.threshold:.3f})")
    val = split["validation"]
    val_score = model.predict(val)
    medium = min(float(np.quantile(val_score, 1 - MEDIUM_TOP)), model.threshold)
    est = ttf_estimates(level(val_score, model.threshold, medium), val["target_incident"].to_numpy(),
                        seconds_to_next_incident(val, incs))                       # learned on validation only
    ttf = ttf_check(level(model.predict(test), model.threshold, medium), y, seconds_to_next_incident(test, incs), est)
    # playbook rule: claim a time-to-failure only if it beats "half the horizon" by at least `ttf_min_gain`
    gain = SETTINGS.get("ttf_min_gain", 0.10)
    ttf["claimed"] = bool(ttf.get("n")) and ttf["median_abs_error_s"] <= (1 - gain) * ttf["baseline_half_horizon_error_s"]
    if not ttf["claimed"]:
        ttf["note"] = (f"not claimed: the estimate is not {gain:.0%} better than guessing half the horizon"
                       + (" (incidents arrive about evenly within the horizon)" if ttf.get("n") else ""))
    pred = to_predictions(after, model, evidence, dataset, name, medium, est if ttf["claimed"] else None)
    schema.write(pred, "predictions", out / "predictions.parquet")

    report.update(status="SUCCESS", seconds=round(time.time() - t0, 1), threshold=round(model.threshold, 4),
                  medium_threshold=round(medium, 4),
                  split={k: str(v) for k, v in split["boundaries"].items()},
                  rows_train=len(split["train"]), rows_validation=len(split["validation"]), rows_test=len(test),
                  test_metrics={k: (round(v, 4) if isinstance(v, float) else v) for k, v in metrics.items()},
                  test_baselines=baselines, time_to_failure=ttf, predictions_written=len(pred),
                  first_prediction_as_of=str(pred["as_of"].min()) if len(pred) else None,
                  predictions_by_level=pred["risk_level"].value_counts().to_dict(),
                  note="predictions are written only after the training period; validation rows chose the threshold, "
                       "test rows are the only ones scored")
    dod = definition_of_done(report, SETTINGS)                                   # playbooks/prediction.md
    report["definition_of_done"] = {"summary": done_summary(dod), "checks": dod}
    (out / "prediction_report.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    return report


def score(dataset: str, out_dir, model_dir, since=None) -> dict:
    """Scoring mode for a live replay: apply the model the full run trained (never retrained here) to the
    windows in `out_dir`, writing predictions for windows ending at or after `since`. The held-out test
    results and definition of done are the full run's: they describe this same model."""
    t0 = time.time()
    out, md = Path(out_dir), Path(model_dir)
    full = json.loads((md / "prediction_report.json").read_text(encoding="utf-8"))
    if full.get("status") != "SUCCESS" or not (md / "prediction_model.joblib").exists():
        report = {"dataset": dataset, "status": "SKIPPED", "mode": "scoring",
                  "reason": "the full run has no trained prediction model"}
        (out / "prediction_report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
        return report
    model = RiskModel.load(str(md / "prediction_model.joblib"))
    windows = pd.read_parquet(out / "windows.parquet")
    anoms = pd.read_parquet(out / "anomalies.parquet") if (out / "anomalies.parquet").exists() else None
    sig, evidence = to_signals(windows, anoms)
    sig["_sig_row"] = np.arange(len(sig))
    rows = build_prediction_features(sig)
    if "log_hours_since_incident" in model.numeric:
        incs = (to_incidents(pd.read_parquet(out / "incidents.parquet"), set(sig["component"]))
                if (out / "incidents.parquet").exists() else pd.DataFrame(columns=["start_time", "components"]))
        rows = add_history_features(rows, incs)                  # past failures only (strictly before each window)
    if since is not None:
        rows = rows[pd.to_datetime(rows["window_end"]).dt.tz_localize(None) >= pd.Timestamp(since)]
    rows = rows.copy()
    rows["risk_probability"] = model.predict(rows) if len(rows) else []
    name = f"IncidentPredictionAgent logistic_regression (trained in the full run, alert threshold {model.threshold:.3f})"
    pred = to_predictions(rows, model, evidence, dataset, name, float(full["medium_threshold"]), None)
    schema.write(pred, "predictions", out / "predictions.parquet")
    report = {k: full.get(k) for k in ("horizon_minutes", "threshold", "medium_threshold", "split", "test_metrics",
                                       "test_baselines", "time_to_failure", "definition_of_done")}
    report.update(dataset=dataset, status="SUCCESS", mode="scoring", seconds=round(time.time() - t0, 1),
                  predictions_written=len(pred), predictions_by_level=pred["risk_level"].value_counts().to_dict(),
                  note="scored with the model trained in the full run; test metrics are that model's held-out results")
    (out / "prediction_report.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    return report


if __name__ == "__main__":
    for ds in sys.argv[1:] or ["openstack"]:
        r = run(ds)
        print(f"\n== {ds}: {r.get('status')} {r.get('reason', '')}")
        for k in ("rows", "positive_rate", "threshold", "medium_threshold", "test_metrics", "test_baselines", "time_to_failure",
                  "predictions_written", "predictions_by_level", "seconds", "definition_of_done"):
            if k in r:
                print(f"  {k}: {r[k]}")
