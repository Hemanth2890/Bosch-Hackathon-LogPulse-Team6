"""The prediction agent's schema adapter: schema windows/incidents in, schema `predictions` out."""
import json

import numpy as np
import pandas as pd

from backend.config import schema
from backend.prediction import schema_adapter as sa

T0 = pd.Timestamp("2005-06-01")


def _windows(n=2000, step="5min"):
    t = pd.date_range(T0, periods=n, freq=step)
    rows = []
    for scope, value in (("all", "ALL"), ("rack", "R01")):
        rng = np.random.default_rng(0 if scope == "all" else 1)
        err = rng.poisson(1, n).astype(int)
        for k in range(150, n, 150):                 # errors climb in the 30 min before each incident
            err[k - 4:k] += 20
        rows.append(pd.DataFrame({"dataset": "bgl", "scope": scope, "scope_value": value, "window_start": t,
                                  "window_end": t + pd.Timedelta(step), "n_events": 100, "n_warn": 2, "n_error": err,
                                  "n_fatal": 0, "error_rate": err / 100, "n_templates": 5, "n_new_templates": 0,
                                  "template_counts": "{}", "n_labeled": 0}))
    return pd.concat(rows, ignore_index=True)


def _incidents(n=2000):
    t = pd.date_range(T0, periods=n, freq="5min")
    return pd.DataFrame([{"incident_id": f"I{k}", "dataset": "bgl", "start": t[k], "end": t[k] + pd.Timedelta("2min"),
                          "services": '["KERNEL"]', "hosts": '["R01-M0-N0-C:J02-U01"]', "label_type": "KERNDTLB", "n_events": 3}
                         for k in range(150, n, 150)])


def test_schema_tables_are_translated_for_the_agent():
    w = _windows(200)
    anoms = pd.DataFrame([{"anomaly_id": "A1", "scope": "all", "scope_value": "ALL", "start": T0 + pd.Timedelta("20min"),
                           "end": T0 + pd.Timedelta("30min"), "evidence_event_ids": '["bgl:f:9"]'}])
    sig, ev = sa.to_signals(w, anoms)
    assert set(sig["component"]) == {"all:ALL", "rack:R01"}
    assert {"log_count", "error_count", "warning_count", "error_ratio", "anomaly_score", "persistence"} <= set(sig.columns)
    hot = sig[sig["anomaly_score"] == 1]
    assert len(hot) == 4 and hot["persistence"].max() == 2          # 2 windows x 2 scopes; "all" anomalies reach every scope
    assert all(ev[i] == ["bgl:f:9"] for i in hot.index)
    inc = sa.to_incidents(_incidents(400), set(sig["component"]))
    assert inc.loc[0, "components"] == ["all:ALL", "rack:R01"]       # service:KERNEL has no window rows: dropped


def test_adapter_writes_schema_predictions_only_after_training(tmp_path):
    _windows().to_parquet(tmp_path / "windows.parquet")
    _incidents().to_parquet(tmp_path / "incidents.parquet")
    r = sa.run("bgl", tmp_path)
    assert r["status"] == "SUCCESS"
    p = pd.read_parquet(tmp_path / "predictions.parquet")
    schema.validate(p, "predictions")
    assert set(p["risk_level"]) <= {"Low", "Medium", "High"} and (p["horizon_s"] == 1800).all()
    assert p["as_of"].min() >= pd.Timestamp(r["split"]["train_validation"]).tz_localize(None)   # never in-sample
    f = json.loads(p.sort_values("risk_score").iloc[-1]["top_factors"])
    assert f and {"feature", "value", "contribution"} <= set(f[0])
    assert r["test_metrics"]["pr_auc"] > r["test_baselines"]["chance_pr_auc (= positive rate)"]
    warned = p["risk_level"].isin(["Medium", "High"])                   # time to failure only where a risk is raised
    assert p.loc[~warned, "time_to_failure_s"].isna().all()
    if r["time_to_failure"]["claimed"]:                                 # written only when it beats half the horizon
        assert p.loc[warned, "time_to_failure_s"].between(0, 1800).all()
    else:
        assert p["time_to_failure_s"].isna().all()
    dod = {c["check"]: c["status"] for c in r["definition_of_done"]["checks"]}
    assert dod["no prediction is written for a time the model trained on"] == "Pass" and dod["beats chance"] == "Pass"


def test_seconds_to_next_incident_is_per_component():
    rows = pd.DataFrame({"component": ["rack:R1", "rack:R1", "rack:R2"],
                         "window_end": pd.to_datetime(["2005-06-01 10:00", "2005-06-01 11:00", "2005-06-01 10:00"])})
    inc = pd.DataFrame({"start_time": pd.to_datetime(["2005-06-01 10:20"]), "components": [["rack:R1"]]})
    got = sa.seconds_to_next_incident(rows, inc)
    assert got[0] == 1200 and np.isnan(got[1]) and np.isnan(got[2])      # past incidents and other racks don't count


def test_no_incidents_means_no_predictions(tmp_path):
    _windows(300).to_parquet(tmp_path / "windows.parquet")
    assert sa.run("bgl", tmp_path)["status"] == "SKIPPED" and not (tmp_path / "predictions.parquet").exists()
