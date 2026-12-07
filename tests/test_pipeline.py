"""Fast checks on the 2k samples.   python -m pytest -q"""
import warnings

import numpy as np
import pandas as pd
import pytest

from logpulse.detectors import robust_z
from logpulse.ingest import ingest
from logpulse.metrics import choose_window, compute_metrics
from logpulse.registry import load_registry
from logpulse.schema import COLUMNS
from logpulse.severity import SeverityModel, apply_model, build_table, incident_severity, rule_floor

warnings.filterwarnings("ignore")
REG = load_registry()


@pytest.fixture(scope="module")
def frames():
    return {k: ingest(p, "sample")[0] for k, p in REG.items()}


def test_one_dataset_per_category():
    cats = [p["category"] for p in REG.values()]
    assert len(cats) == len(set(cats)) == 6


@pytest.mark.parametrize("key", list(REG))
def test_ingest_every_line(key):
    df, st = ingest(REG[key], "sample")
    assert st.total_lines == 2000 and st.parse_rate == 1.0
    assert list(df.columns) == COLUMNS
    assert df["timestamp"].notna().all() and df["timestamp"].is_monotonic_increasing
    assert df["template_id"].nunique() > 5
    assert set(df["level"]) <= {"INFO", "WARN", "ERROR", "FATAL"}
    assert df["label"].isin([0, 1]).all()


def test_bgl_gold_labels(frames):
    df = frames["bgl"]
    assert (df["label_source"] == "gold").all() and df["label"].sum() == 143
    # the motivating fact: native FATAL is not the same as a real alert
    fatal = df["native_level"] == "FATAL"
    assert fatal.sum() == 347 and (fatal & (df["label"] == 0)).sum() == 204


def test_unlabeled_datasets_get_silver_labels(frames):
    for k in ["openstack", "linux", "android", "openssh", "proxifier"]:
        assert (frames[k]["label_source"] == "silver").all()


def test_openstack_latency_and_services(frames):
    df = frames["openstack"]
    assert df["latency_ms"].notna().sum() > 500
    assert {"nova-api", "nova-compute", "nova-scheduler"} <= set(df["service"])


def test_year_rollover_proxifier(frames):
    ts = frames["proxifier"]["timestamp"]
    assert ts.dt.year.nunique() == 2


def test_robust_z_is_causal():
    x = pd.Series([1.0] * 30 + [50.0] + [1.0] * 5)
    z = robust_z(x, history=20, floor=1.0)
    assert z.iloc[30] > 10 and abs(z.iloc[29]) < 1e-9


def test_metrics_shape(frames):
    df = frames["openssh"]
    w = choose_window(df["timestamp"])
    m = compute_metrics(df, w)
    sysm = m[m["scope"] == "system"]
    assert sysm["log_count"].sum() == len(df)
    assert (sysm["error_rate"].between(0, 1)).all()


def test_severity_classifier(frames):
    model = SeverityModel.fit(build_table(frames))
    assert model.explain("kernel Out of memory: Killed process 77")["severity"] == "CRITICAL"
    assert model.explain("sshd Failed password for root from 1.2.3.4 port 22 ssh2")["severity"] == "WARN"
    assert model.explain("service started successfully")["severity"] == "INFO"
    bgl = apply_model(model, frames["bgl"])
    alerts = bgl["label"] == 1
    assert (bgl.loc[alerts, "sev_class"] == "CRITICAL").mean() > 0.9   # in-sample sanity only


def test_rule_floor_raises_masked_status(frames):
    df = frames["openstack"]
    floor = rule_floor(df, REG["openstack"]["severity_rules"])
    assert (floor[df["content"].str.contains("status: 404").to_numpy()] == 1).all()


def test_incident_severity_ignores_labels():
    lines = pd.DataFrame({"sev_pred": [3, 2, 0], "entity": ["a", "b", "c"], "service": ["x", "x", "y"],
                          "label": [1, 1, 1], "label_source": ["gold"] * 3})
    inc = {"votes": 1, "windows": 1, "labeled_anomaly_lines": 3}
    with_labels = incident_severity(inc, lines)
    no_labels = incident_severity(inc, lines.assign(label=0, label_source="silver"))
    assert with_labels == no_labels
