"""Fast tests for the Log Analysis Agent pieces (python -m pytest -q tests)."""
import json

import numpy as np
import pandas as pd

from backend.config import schema
from backend.detection import duration_detector, statistical_detector
from backend.detection.severity_classifier import classify
from backend.features.entity_features import build_entities
from backend.features.window_features import build_windows, prepare


def _events(n=300):
    t = pd.Timestamp("2017-05-16")
    df = pd.DataFrame({
        "event_id": [f"x:f:{i}" for i in range(n)], "ts": [t + pd.Timedelta(seconds=10 * i) for i in range(n)],
        "service": "nova-api", "host": None, "rack": None, "level": "INFO", "severity": np.int8(0),
        "template_id": [f"OS-{i % 3}" for i in range(n)], "template": [f"tpl {i % 3}" for i in range(n)],
        "latency_ms": 250.0, "status_code": 200, "duration_s": np.nan, "duration_kind": None,
        "label": np.nan, "label_type": None, "entity_id": None})
    for c in ("service", "host", "rack", "level", "template_id", "template"):
        df[c] = df[c].astype("category")
    return df


def test_windows_follow_schema_and_keep_empty_windows():
    df = _events()
    df = pd.concat([df.iloc[:100], df.iloc[160:]])          # a 10-minute hole inside the segment
    w = build_windows(prepare(df.reset_index(drop=True), "1min"), "openstack", "1min")
    schema.validate(w, "windows")
    a = w[w["scope"] == "all"]
    assert (a["n_events"] == 0).sum() >= 8 and a["n_events"].sum() == len(df)
    assert json.loads(a["template_counts"].iloc[0])


def test_robust_z_is_past_only_and_floored():
    x = pd.Series([0.0] * 30 + [1.0])                          # flat baseline, +1: NOT an anomaly
    assert statistical_detector.robust_z(x, 20, 1.0).iloc[-1] < 3.5
    y = pd.Series([1.0] * 30 + [40.0])
    z = statistical_detector.robust_z(y, 20, 1.0)
    assert z.iloc[-1] > 10 and z.iloc[29] == 0


def test_severity_is_schema_enum_with_reasons():
    hi = classify({"max_severity": 4, "n_fatal": 50, "n_hosts": 30, "n_services": 3, "votes": 3})
    lo = classify({"max_severity": 0, "votes": 1})
    assert hi["severity"] == "High" and lo["severity"] == "Low" and hi["breakdown"]
    assert {hi["severity"], lo["severity"]} <= set(schema.RISK_LEVELS)


def test_duration_detector_flags_slow_vm():
    rows, t = [], pd.Timestamp("2017-05-16")
    for i in range(40):
        spawn = 50.0 if i == 7 else 20 + 0.3 * np.sin(i)
        for k, (tpl, d, kind) in enumerate([("[instance: <UUID>] Creating image", np.nan, None),
                                            ("[instance: <UUID>] Took <NUM> seconds to spawn", spawn, "spawn")]):
            rows.append({"event_id": f"e{i}{k}", "ts": t + pd.Timedelta(minutes=i, seconds=k * spawn), "entity_id": f"vm{i}",
                         "template": tpl, "template_id": f"OS-{k}", "duration_s": d, "duration_kind": kind,
                         "label": 1.0 if i == 7 else 0.0, "label_type": None, "service": "nova-compute", "_err": False})
    df = pd.DataFrame(rows)
    ent = build_entities(df, "openstack")
    schema.validate(ent, "entities")
    hits = duration_detector.detect(ent, df, 5.0)
    assert [h["entity_id"] for h in hits] == ["vm7"] and hits[0]["evidence_event_ids"]


def test_partial_file_edge_window_is_not_a_volume_drop():
    df = prepare(_events(545), "5min")                       # ~91 min of steady traffic, ends 40 s into the last window
    w = build_windows(df, "openstack", "5min")
    a = w[w["scope"] == "all"].reset_index(drop=True)
    assert a["f_coverage"].iloc[-1] < 0.5 and a["f_coverage"].iloc[5] == 1.0
    flags = statistical_detector.detect(a, 20, 3.5)
    assert not flags["stat_flag"].iloc[-1]                     # low count at the file edge is not flagged


def test_extreme_duration_is_high_severity():
    assert classify({"max_severity": 0, "votes": 1, "duration_z": 20})["severity"] == "High"
    assert classify({"max_severity": 0, "votes": 1, "duration_z": 11})["severity"] == "Medium"


def test_early_warning_and_chance_baseline():
    from backend.detection import early_signals
    t = pd.Timestamp("2017-05-16")
    gt = pd.DataFrame({"incident_id": ["GT-1"], "start": [t + pd.Timedelta("3h")], "end": [t + pd.Timedelta("3h10min")],
                       "label_type": [None]})
    inc = [{"anomaly_id": "A1", "start": t + pd.Timedelta("2h30min"), "end": t + pd.Timedelta("2h35min"), "severity": "High",
            "signal": "error_rate", "reasons": ["error_rate spike"], "evidence_event_ids": ["x:f:1"], "kind": "window"}]
    warn = early_signals.early_warnings(inc, gt, "5min", pd.Timedelta("60min"))
    assert warn and warn[0]["type"] == "precursor" and warn[0]["lead_min"] == 30.0 and inc[0]["early_warning_for"] == ["GT-1"]
    win = pd.DataFrame({"window_start": pd.date_range(t, periods=288, freq="5min"), "n_events": 10})
    chance = early_signals.chance_rate(inc, gt, win, "5min", pd.Timedelta("60min"))
    assert chance is not None and chance < 10                   # one alert in a day: rarely right before a random moment
    assert early_signals.warning_summary(warn, 1, chance)["verdict"] == "precursor alerts beat chance"
