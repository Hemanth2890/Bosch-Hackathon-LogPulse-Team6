"""Integration tests: Agent adapter contract, published data, and every dashboard page.

    python -m pytest -q tests/test_dashboard_integration.py
"""
import json
import os
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from integration import publish  # noqa: E402
from integration.contract import ANOMALY_COLUMNS, AgentRun, ContractError, validate  # noqa: E402

PUBLISHED = ROOT / "data" / "published"
# page file -> its title, so a page that silently falls back to the Overview fails the test
TITLES = {"logs": "Log explorer", "anomalies": "Anomalies", "incidents": "Incidents", "investigate": "Investigation",
          "root_cause": "Root causes", "risk": "Risk forecast", "actions": "Recommended actions"}
DATASETS = [d for d in ("bgl", "openstack") if (PUBLISHED / d / "manifest.json").exists()]


# ---------------------------------------------------------------- a stand-in for any other Agent

def _fake_run(tmp: Path) -> AgentRun:
    """What a different Agent's adapter would return. Built from scratch, no backend code."""
    t = pd.Timestamp("2024-01-01")
    ev = pd.DataFrame({
        "event_id": [f"x:f:{i}" for i in range(40)], "dataset": "openstack",
        "ts": [t + pd.Timedelta(seconds=30 * i) for i in range(40)], "service": "svc", "component": None,
        "host": "h1", "rack": None, "midplane": None, "level": ["ERROR" if i == 20 else "INFO" for i in range(40)],
        "level_raw": "INFO", "severity": 0, "template_id": "T-1", "template": "tpl", "message": "m",
        "raw": [f"line {i}" for i in range(40)], "entity_id": None, "trace_id": None, "latency_ms": None,
        "status_code": None, "duration_s": None, "duration_kind": None, "label": None, "label_src": None,
        "label_type": None, "source_file": "f.log", "line_no": range(1, 41)})
    events_file = tmp / "events.parquet"
    ev.to_parquet(events_file, index=False)
    a = pd.DataFrame([{
        "anomaly_id": "OTHER-1", "dataset": "openstack", "kind": "window", "scope": "all", "scope_value": "ALL",
        "start": t + pd.Timedelta(minutes=10), "end": t + pd.Timedelta(minutes=11), "detector": "other_model",
        "signal": "error_events", "score_raw": 0.9, "score_pct": 1.0, "severity": "High", "points": -1,
        "severity_breakdown": json.dumps(["model says high"]), "reasons": json.dumps(["error burst"]),
        "is_transient": True, "features": "{}", "services": json.dumps({"svc": 1}), "hosts": "{}", "racks": "{}",
        "evidence_event_ids": json.dumps(["x:f:20"]), "explanation": "error burst"}])
    w = pd.DataFrame({"window_start": pd.date_range(t, periods=20, freq="1min")})
    w["window_end"], w["n_events"], w["n_error"] = w["window_start"] + pd.Timedelta("1min"), 2, 0
    summary = {"dataset": "openstack", "window": "1min", "lookback_s": 300, "events_total": 40,
               "start": str(t), "end": str(t + pd.Timedelta(minutes=20)), "n_templates": 1,
               "detection": {"windows": 20, "anomalies": 1, "ground_truth_incidents": 0},
               "evaluation": {"available": False}, "most_affected": {"services": ["svc"]},
               "early_signals": {"source": None, "lookback": None, "metric_precursors": [], "template_precursors": []}}
    return AgentRun("openstack", "Other Agent", summary, a, w, str(events_file), ev["event_id"])


def test_contract_rejects_incomplete_output(tmp_path):
    run = _fake_run(tmp_path)
    run.anomalies = run.anomalies.drop(columns=["reasons"])
    with pytest.raises(ContractError):
        validate(run)


def test_context_ids_takes_neighbours_in_time_order():
    order = pd.Series([f"e{i}" for i in range(10)])
    assert publish.context_ids(order, {"e5"}, 2) == ["e3", "e4", "e5", "e6", "e7"]
    assert publish.context_ids(order, {"e0"}, 2) == ["e0", "e1", "e2"]


def test_another_agent_drives_the_dashboard_without_dashboard_changes(tmp_path, monkeypatch):
    out = tmp_path / "published"
    publish.write(_fake_run(tmp_path), out / "openstack")
    monkeypatch.setenv("LOGPULSE_DATA_DIR", str(out))
    import streamlit as st
    from streamlit.testing.v1 import AppTest
    st.cache_data.clear()  # the data dir differs between tests; production sets it once
    for page in ("overview", "anomalies", "investigate", "incidents", "logs", "root_cause", "risk", "actions"):
        at = AppTest.from_file(str(ROOT / "dashboard" / "streamlit_app.py"), default_timeout=60)
        at.switch_page(f"views/{page}.py")
        at.run()
        assert not at.exception, (page, [e.value for e in at.exception])
        if page in TITLES:
            assert at.title and at.title[0].value == TITLES[page], (page, [t.value for t in at.title])


# ---------------------------------------------------------------- the published data itself

@pytest.mark.parametrize("ds", DATASETS)
def test_published_files_follow_the_contract(ds):
    a = pd.read_parquet(PUBLISHED / ds / "anomalies.parquet")
    assert set(ANOMALY_COLUMNS) <= set(a.columns) and a["anomaly_id"].is_unique
    ev = pd.read_parquet(PUBLISHED / ds / "events.parquet", columns=["event_id", "is_evidence"])
    cited = {e for ids in a["evidence_event_ids"] for e in json.loads(ids)}
    assert cited <= set(ev["event_id"]), "every evidence id must be readable in the dashboard"
    assert set(ev.loc[ev["is_evidence"], "event_id"]) == cited


@pytest.mark.parametrize("ds", DATASETS)
def test_dashboard_incident_outcomes_match_agent_evaluation(ds, monkeypatch):
    """The Incidents page recomputes detection per incident; it must agree with the Agent's own numbers."""
    monkeypatch.delenv("LOGPULSE_DATA_DIR", raising=False)
    sys.path.insert(0, str(ROOT / "dashboard"))
    import data
    s = data.summary(ds)
    il = s["evaluation"].get("incident_level")
    if not il:
        pytest.skip("no labels")
    o = data.incident_outcomes(ds)
    assert round(100 * (o["outcome"] != "missed").mean(), 1) == il["detected_pct"]
    assert round(100 * (o["outcome"] == "early").mean(), 1) == il["early_pct"]


@pytest.mark.parametrize("ds", DATASETS)
def test_every_page_renders_on_published_data(ds, monkeypatch):
    monkeypatch.delenv("LOGPULSE_DATA_DIR", raising=False)
    import streamlit as st
    from streamlit.testing.v1 import AppTest
    st.cache_data.clear()  # the data dir differs between tests; production sets it once
    for page in ("overview", "logs", "anomalies", "incidents", "investigate", "root_cause", "risk", "actions"):
        at = AppTest.from_file(str(ROOT / "dashboard" / "streamlit_app.py"), default_timeout=120)
        at.session_state["ds"] = ds
        at.switch_page(f"views/{page}.py")
        at.run()
        assert not at.exception, (ds, page, [e.value for e in at.exception])
        if page in TITLES:
            assert at.title and at.title[0].value == TITLES[page], (ds, page, [t.value for t in at.title])


@pytest.mark.parametrize("ds", DATASETS)
def test_early_warnings_match_agent_summary(ds):
    """Every early warning cites a published anomaly, and the counts equal the Agent's own summary."""
    p = PUBLISHED / ds / "early_warnings.parquet"
    s = json.loads((PUBLISHED / ds / "summary.json").read_text(encoding="utf-8")).get("early_warnings", {})
    if not p.exists():
        pytest.skip("this Agent run published no early warnings")
    w = pd.read_parquet(p)
    a = pd.read_parquet(PUBLISHED / ds / "anomalies.parquet", columns=["anomaly_id"])
    assert set(w["warning_anomaly_id"]) <= set(a["anomaly_id"])
    assert len(w) == s["warned"] and int((w["type"] == "precursor").sum()) == s["precursor"]


@pytest.mark.parametrize("ds", DATASETS)
def test_agent_outputs_cite_only_published_lines(ds):
    """Root causes, risks and actions on the dashboard may only cite log lines that can be opened there."""
    from integration.publish_agents import cited_ids
    tables = {n: pd.read_parquet(PUBLISHED / ds / n) if (PUBLISHED / ds / n).exists() else None
              for n in ("rca.parquet", "recommendations.parquet", "predictions.parquet")}
    if all(t is None for t in tables.values()):
        pytest.skip("agent outputs not published")
    ev = set(pd.read_parquet(PUBLISHED / ds / "events.parquet", columns=["event_id"])["event_id"])
    assert cited_ids(*tables.values()) <= ev
    for t in tables.values():
        assert t is None or not [c for c in t.columns if c.startswith("f_")], "label columns must not be published"
