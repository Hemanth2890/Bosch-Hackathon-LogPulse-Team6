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


def test_standard_z_score_uses_past_mean_and_std():
    x = pd.Series([10.0, 12.0] * 15 + [30.0])               # mean 11, std ~1.02, then a spike
    z, mean, std = statistical_detector.standard_z(x, 20, 1.0)
    assert abs(mean.iloc[-1] - 11) < 1e-9 and abs(std.iloc[-1] - x.iloc[10:30].std()) < 1e-9
    assert abs(z.iloc[-1] - (30 - 11) / max(std.iloc[-1], 1.0)) < 1e-9 and z.iloc[-1] > 3
    out = statistical_detector.detect(pd.DataFrame({"n_error": x}), 20, 3.5, 3.0)
    assert out["stat_flag"].iloc[-1] and "std=" in out["stat_reasons"].iloc[-1][0]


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


def test_partial_windows_at_file_edges_have_low_coverage():
    from backend.features.window_features import coverage, window_index
    t = pd.Timestamp("2017-05-16")
    ts = pd.Series([t + pd.Timedelta(seconds=s) for s in range(0, 1800, 10)] + [t + pd.Timedelta(minutes=29, seconds=50)])
    ts = pd.concat([ts, pd.Series([t + pd.Timedelta(hours=5, seconds=s) for s in range(0, 610, 10)])]).reset_index(drop=True)
    idx = window_index(ts, "5min")
    cov = coverage(ts, idx, "5min")
    assert cov[t] == 1.0 and cov[t + pd.Timedelta(minutes=25)] > 0.8         # (almost) full: kept for detection
    assert cov[t + pd.Timedelta(hours=5, minutes=10)] < 0.2                  # last window of a file: 10 s of 5 min
