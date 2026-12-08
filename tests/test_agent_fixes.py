"""Past-only rules behind the Day 2 fixes: correlation history/burst, prediction history features,
time-to-failure withholding and the Log Analysis definition of done."""
import json

import numpy as np
import pandas as pd

from backend.correlation.history import History, burst_scores, history_score
from backend.detection.playbook import definition_of_done as la_done
from backend.prediction.playbook import definition_of_done as pred_done
from backend.prediction.schema_adapter import HISTORY_FEATURES, add_history_features

T0 = pd.Timestamp("2005-06-01 00:00")


def _inc(start, cands, minutes=10):
    return {"start": start, "end": start + pd.Timedelta(minutes=minutes),
            "root_causes": [{"component": c} for c in cands]}


def test_history_only_counts_failures_settled_before_the_incident():
    gt = pd.DataFrame([{"incident_id": "G1", "start": T0, "end": T0 + pd.Timedelta("5min"), "services": '["KERNEL"]'}])
    h = History(gt, {"gt_tolerance": "15min", "history_settle": "1h"})
    h.add(_inc(T0, ["DISCOVERY", "KERNEL"]))
    assert h.prior(T0 + pd.Timedelta("30min")) == {}                       # not settled yet: no peeking
    later = h.prior(T0 + pd.Timedelta("3h"))
    assert later == {"DISCOVERY": (0, 1), "KERNEL": (1, 1)}
    assert history_score(later, "KERNEL") > 0.5 > history_score(later, "DISCOVERY")
    assert history_score({}, "ANY") == 0.5                                 # no history: no effect


def test_history_ignores_incidents_without_a_labelled_failure():
    h = History(pd.DataFrame(columns=["incident_id", "start", "end", "services"]), {})
    h.add(_inc(T0, ["APP"]))
    assert h.prior(T0 + pd.Timedelta("1D")) == {}


def test_burst_is_low_for_a_service_that_always_logs_errors():
    ts = pd.date_range(T0 - pd.Timedelta("23h"), T0, freq="1min")
    noisy = pd.DataFrame({"ts": ts, "service": "DISCOVERY", "severity": 3, "event_id": [f"e{i}" for i in range(len(ts))]})
    ab = pd.DataFrame({"ts": [T0 + pd.Timedelta("1min")] * 4, "service": ["DISCOVERY", "DISCOVERY", "KERNEL", "KERNEL"],
                       "severity": [3, 3, 3, 3]})
    b = burst_scores(ab, noisy.astype({"ts": "datetime64[ns]"}), T0, T0 + pd.Timedelta("5min"), {})
    assert b["KERNEL"] == 1.0 and b["DISCOVERY"] < 0.2


def test_prediction_history_features_never_see_the_labelled_future():
    rows = pd.DataFrame({"component": "all:ALL", "window_end": pd.date_range(T0, periods=6, freq="5min", tz="UTC"),
                         "error_count": [0, 1, 2, 3, 4, 5.0], "anomaly_score": 0.0, "rare_template_count": 0.0})
    incs = pd.DataFrame([{"start_time": T0 + pd.Timedelta("12min"), "components": ["all:ALL"]}])
    out = add_history_features(rows, incs)
    assert set(HISTORY_FEATURES) <= set(out.columns)
    assert list(out["incidents_24h"]) == [0, 0, 0, 1, 1, 1]                 # counted only after it started
    assert out["errors_1h"].iloc[0] == 0 and out["errors_1h"].iloc[2] == 1   # current window excluded


def test_time_to_failure_tie_is_withheld_not_claimed():
    s = {"horizon_minutes": 30, "min_lift": 1.25, "max_false_alarms_per_day": 10, "ttf_min_gain": 0.1}
    rep = {"status": "SUCCESS", "split": {"train_validation": "2005-01-01", "validation_test": "2005-02-01", "embargo_minutes": 30},
           "test_metrics": {"pr_auc": 0.05, "false_alarms_per_day": 1},
           "test_baselines": {"chance_pr_auc (= positive rate)": 0.01, "component_base_rate_pr_auc": 0.03},
           "time_to_failure": {"n": 10, "median_abs_error_s": 450.0, "baseline_half_horizon_error_s": 451.0, "claimed": False}}
    last = pred_done(rep, s)[-1]
    assert "withheld" in last["check"] and last["status"] == "Pass"
    rep["time_to_failure"]["claimed"] = True                                # claiming a tie is a Fail
    assert pred_done(rep, s)[-1]["status"] == "Fail"


def test_log_analysis_definition_of_done():
    anoms = pd.DataFrame([{"anomaly_id": "A1", "severity": "High", "explanation": "x", "signal": "new_template",
                           "start": T0, "end": T0 + pd.Timedelta("5min"), "evidence_event_ids": json.dumps(["e1"])}])
    summary = {"early_signals": {"early_warnings": {"verdict": "no precursor alerts", "precursor_vs_chance": 0}},
               "evaluation": {"ground_truth": False}}
    w = pd.DataFrame({"scope": ["all"], "window_start": [T0], "window_end": [T0 + pd.Timedelta("5min")], "f_coverage": [1.0]})
    checks = la_done(summary, anoms, pd.Series(["e1", "e2"]), w, 0.5)
    by = {c["check"]: c["status"] for c in checks}
    assert by["every anomaly cites real log lines (event_ids that exist in the events file)"] == "Pass"
    assert all(v == "Unverified" for k, v in by.items() if "labelled" in k or "High alerts" in k)
    bad = la_done(summary, anoms.assign(evidence_event_ids='["zz"]'), pd.Series(["e1"]), w, 0.5)
    assert bad[0]["status"] == "Fail"
    assert np.isfinite(len(checks))
