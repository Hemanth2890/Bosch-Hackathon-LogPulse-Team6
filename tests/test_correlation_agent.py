"""Fast tests for the Correlation / Root-cause Agent (python -m pytest -q tests)."""
import json

import numpy as np
import pandas as pd
import pytest

from backend.config import schema
from backend.correlation import evidence_graph, grouping, root_cause
from backend.correlation.evaluate import evaluate
from backend.correlation.rca_table import ensure_registered
from backend.correlation.topology import Topology

S = {"group_gap": "15min", "require_shared_context": True, "abnormal_min_severity": 2,
     "weights": {"earliest": 0.35, "upstream": 0.25, "severity": 0.2, "impact": 0.2},
     "location_share": 0.5, "evidence_per_cause": 5, "timeline_max": 20, "gt_tolerance": "15min"}
T0 = pd.Timestamp("2005-08-24 04:00")


class _Topo(Topology):
    """APP depends on KERNEL, KERNEL on HARDWARE (like data/metadata/topology/bgl_topology.yaml)."""
    def __init__(self):
        super().__init__(None)
        self.components = {"app": {"dependencies": ["KERNEL"]}, "kernel": {"dependencies": ["HARDWARE"]},
                           "hardware": {"dependencies": []}}
        self.names = {"app": "APP", "kernel": "KERNEL", "hardware": "HARDWARE"}


def _events():
    """KERNEL breaks first on one node of rack R30; APP errors follow; plus background INFO lines."""
    rows = []
    for i in range(40):                                                  # background
        rows.append((T0 + pd.Timedelta(seconds=30 * i), "KERNEL", f"R1{i % 5}-M0-N1-C:J02-U01", 0, "BGL-1", "generating core"))
    for i in range(10):                                                  # KERNEL fatal on one node, from 04:05
        rows.append((T0 + pd.Timedelta(minutes=5, seconds=10 * i), "KERNEL", "R30-M0-N9-C:J16-U01", 4, "BGL-6", "data TLB error interrupt"))
    for i in range(4):                                                   # APP follows at 04:07
        rows.append((T0 + pd.Timedelta(minutes=7, seconds=10 * i), "APP", "R30-M0-N9-I:J18-U11", 4, "BGL-9", "ciod: Link has been severed"))
    rows.append((T0 + pd.Timedelta(hours=3), "MMCS", None, 2, "BGL-20", "idoproxy error"))   # unrelated, much later
    df = pd.DataFrame(rows, columns=["ts", "service", "host", "severity", "template_id", "template"])
    df = df.sort_values("ts", kind="stable").reset_index(drop=True)
    df["event_id"] = [f"bgl:BGL:{i + 1}" for i in range(len(df))]
    df["rack"] = df["host"].str.extract(r"^(R\d+)", expand=False)
    df["midplane"] = df["host"].str.extract(r"^(R\d+-M\d)", expand=False)
    df["severity"] = df["severity"].astype("int8")
    df["level"] = df["severity"].map({0: "INFO", 2: "ERROR", 4: "FATAL"})
    df["entity_id"] = None
    df["component"] = None
    return df


def _anomalies(ev):
    ids = lambda s: json.dumps(ev.loc[(ev["service"] == s) & (ev["severity"] >= 2), "event_id"].head(2).tolist())
    a = pd.DataFrame([
        {"anomaly_id": "BGL-A00001", "scope": "all", "scope_value": "ALL", "start": T0 + pd.Timedelta(minutes=5),
         "end": T0 + pd.Timedelta(minutes=10), "severity": "High", "explanation": "n_fatal spike", "evidence_event_ids": ids("KERNEL")},
        {"anomaly_id": "BGL-A00002", "scope": "all", "scope_value": "ALL", "start": T0 + pd.Timedelta(minutes=15),
         "end": T0 + pd.Timedelta(minutes=20), "severity": "Medium", "explanation": "error_rate spike", "evidence_event_ids": ids("APP")},
        {"anomaly_id": "BGL-A00003", "scope": "all", "scope_value": "ALL", "start": T0 + pd.Timedelta(hours=3),
         "end": T0 + pd.Timedelta(hours=3, minutes=5), "severity": "Low", "explanation": "new template", "evidence_event_ids": ids("MMCS")},
    ])
    a["evidence"] = a["evidence_event_ids"].map(json.loads)
    return a


def _group(ev, a, topo):
    fps = [grouping.footprint(r, ev, "full") for _, r in a.iterrows()]
    return grouping.group(a, fps, "15min", topo, True)


def test_close_related_anomalies_form_one_incident_and_distant_ones_do_not():
    ev, topo = _events(), _Topo()
    a = _anomalies(ev)
    groups = _group(ev, a, topo)
    assert groups == [[0, 1], [2]]


def test_unrelated_context_keeps_anomalies_apart_even_when_close_in_time():
    fps = [{"services": {"KERNEL"}, "racks": {"R30"}, "hosts": set()},
           {"services": {"MMCS"}, "racks": set(), "hosts": set()}]
    a = pd.DataFrame({"start": [T0, T0 + pd.Timedelta(minutes=5)], "end": [T0 + pd.Timedelta(minutes=5)] * 2})
    assert grouping.group(a, fps, "15min", _Topo(), True) == [[0], [1]]
    assert grouping.group(a, fps, "15min", _Topo(), False) == [[0, 1]]


def test_root_cause_is_the_earliest_upstream_component_with_its_location_and_real_evidence():
    ev, topo = _events(), _Topo()
    a = _anomalies(ev)
    inc = root_cause.build(a.iloc[[0, 1]], ev, "full", topo, S, pd.DataFrame())
    top = inc["root_causes"][0]
    assert top["component"] == "KERNEL"
    assert top["factors"]["earliest"] == 1.0 and top["factors"]["upstream"] == 1.0   # APP depends on KERNEL
    assert top["location"]["kind"] == "host" and top["location"]["value"] == "R30-M0-N9-C:J16-U01"
    assert top["location"]["card"] == "compute card"
    assert inc["evidence_strength"] == "errors"
    assert set(top["evidence_event_ids"]) <= set(ev["event_id"])                     # evidence = real lines
    assert ev.set_index("event_id").loc[top["evidence_event_ids"][0], "template"] == "data TLB error interrupt"
    assert (ev.set_index("event_id").loc[top["evidence_event_ids"], "severity"] >= 2).all()   # no INFO line as evidence
    assert inc["confidence"] == "High"
    assert "HARDWARE" in inc["suspected_dependencies"]                               # upstream, no logs here
    ts = [e["ts"] for e in inc["timeline"]]
    assert ts == sorted(ts)
    assert [e["component"] for e in inc["timeline"] if e["kind"] == "first_abnormal_in_service"] == ["KERNEL", "APP"]


def test_a_cause_spread_over_many_racks_is_not_high_confidence():
    f = {"impact": 0.5}
    causes = [{"score": 0.75, "location": {"kind": "spread"}, "factors": f},
              {"score": 0.3, "location": {"kind": "spread"}, "factors": f}]
    assert root_cause.confidence(causes) == "Medium"
    assert root_cause.confidence(causes[:1]) == "Low"


def test_first_failing_node_with_few_lines_keeps_high_confidence():
    """BGL finding: a node that breaks first with few lines (the rest is noise elsewhere) is a strong cause."""
    causes = [{"score": 0.8, "location": {"kind": "host"}, "factors": {"impact": 0.01}},
              {"score": 0.4, "location": {"kind": "spread"}, "factors": {"impact": 0.99}}]
    assert root_cause.confidence(causes) == "High"


def test_incident_without_warning_or_error_lines_is_statistical_and_low_confidence():
    ev, topo = _events(), _Topo()
    ev["latency_ms"] = np.where(ev["service"] == "KERNEL", 50.0, np.nan)
    quiet = ev[ev["severity"] == 0].reset_index(drop=True)                 # INFO lines only
    a = pd.DataFrame([{"anomaly_id": "X-A1", "scope": "all", "scope_value": "ALL", "start": T0, "end": T0 + pd.Timedelta(minutes=20),
                       "severity": "Medium", "signal": "n_events", "explanation": "n_events spike (z=9)",
                       "evidence_event_ids": json.dumps(quiet["event_id"].head(2).tolist())}])
    a["evidence"] = a["evidence_event_ids"].map(json.loads)
    inc = root_cause.build(a, quiet, "full", topo, S, pd.DataFrame())
    assert inc["evidence_strength"] == "statistical" and inc["confidence"] == "Low"
    assert "statistical only" in inc["explanation"] and "n_events spike" in inc["explanation"]


def test_latency_incident_blames_where_the_slow_requests_are():
    """A latency spike with no errors: the slowest requests (API lines), not other INFO evidence, decide the cause."""
    ev = _events()
    ev = ev[ev["severity"] == 0].copy()
    ev["latency_ms"] = np.nan
    api = ev.index[::4]
    ev.loc[api, "service"] = "nova-api"
    ev.loc[api, "latency_ms"] = np.linspace(100, 3000, len(api))           # slow API requests
    ev = ev.reset_index(drop=True)
    compute_ids = ev.loc[ev["service"] == "KERNEL", "event_id"].head(5).tolist()   # Agent 1 cited other lines
    a = pd.DataFrame([{"anomaly_id": "X-A2", "scope": "all", "scope_value": "ALL", "start": T0, "end": T0 + pd.Timedelta(minutes=20),
                       "severity": "High", "signal": "latency", "explanation": "latency_p95_ms spike",
                       "evidence_event_ids": json.dumps(compute_ids)}])
    a["evidence"] = a["evidence_event_ids"].map(json.loads)
    inc = root_cause.build(a, ev, "full", Topology(None), S, pd.DataFrame())
    assert inc["root_causes"][0]["component"] == "nova-api"
    assert inc["evidence_strength"] == "statistical"


def test_rca_table_follows_the_schema_and_graph_links_evidence():
    ev, topo = _events(), _Topo()
    a = _anomalies(ev)
    inc = root_cause.build(a.iloc[[0, 1]], ev, "full", topo, S, pd.DataFrame())
    ensure_registered()
    top = inc["root_causes"][0]
    row = {"rca_id": "BGL-C0001", "dataset": "bgl", "start": inc["start"], "end": inc["end"], "n_anomalies": 2,
           "anomaly_ids": json.dumps(inc["anomaly_ids"]), "severity": inc["severity"], "services": json.dumps(inc["services"]),
           "timeline": json.dumps(inc["timeline"]), "root_causes": json.dumps(inc["root_causes"]),
           "top_cause": top["component"], "top_score": top["score"], "confidence": inc["confidence"],
           "evidence_strength": inc["evidence_strength"],
           "evidence_event_ids": json.dumps(inc["evidence_event_ids"]), "explanation": inc["explanation"]}
    df = schema.conform(pd.DataFrame([row]), "rca")
    schema.validate(df, "rca")
    g = evidence_graph.build("BGL-C0001", inc, topo)
    kinds = {n["kind"] for n in g["nodes"]}
    assert {"component", "location", "anomaly"} <= kinds
    assert any(e["type"] == "depends_on" and e["source"] == "c:APP" and e["target"] == "c:KERNEL" for e in g["edges"])
    assert any(e["type"] == "came_before" for e in g["edges"])
    with pytest.raises(ValueError):
        schema.validate(df.assign(confidence="Sure"), "rca")


def test_evaluation_uses_labels_only_for_scoring_and_reports_chance():
    ev, topo = _events(), _Topo()
    a = _anomalies(ev)
    inc = root_cause.build(a.iloc[[0, 1]], ev, "full", topo, S, pd.DataFrame())
    rca = pd.DataFrame([{"start": inc["start"], "end": inc["end"], "n_anomalies": 2, "severity": inc["severity"]}])
    gt = pd.DataFrame([{"incident_id": "BGL-GT-0001", "start": T0 + pd.Timedelta(minutes=5), "end": T0 + pd.Timedelta(minutes=8),
                        "services": json.dumps(["KERNEL"]), "hosts": json.dumps(["R30-M0-N9-C:J16-U01"]),
                        "entity_ids": json.dumps([])}])
    rep, matches = evaluate(rca, [inc], gt)
    assert matches == [["BGL-GT-0001"]] and rep["coverage"] == 1.0
    assert rep["root_cause_location"]["rack_hit_rate"] == 1.0 and "rack_chance" in rep["root_cause_location"]
    assert rep["root_cause_service"]["hit_rate"] == 1.0


def test_run_is_a_langgraph_node_that_reports_errors_instead_of_crashing():
    from backend.agents.correlation_agent import CorrelationAgent
    out = CorrelationAgent().run({"dataset": "no_such_dataset", "errors": []})
    assert "errors" in out and out["errors"][0].startswith("correlation[no_such_dataset]")


def test_slow_vm_incident_ignores_routine_warnings_of_other_lines():
    """OpenStack: routine imagecache WARNs in the same minutes must not become the slow VMs' evidence."""
    rows = [(T0 + pd.Timedelta(seconds=i), "nova-compute", 1, "OS-9", "Unknown base file", None) for i in range(5)]
    rows += [(T0 + pd.Timedelta(seconds=10), "nova-compute", 0, "OS-3", "Took <NUM> seconds to spawn the instance", "vm-1"),
             (T0 + pd.Timedelta(seconds=11), "nova-compute", 0, "OS-4", "Instance spawned successfully", "vm-1")]
    ev = pd.DataFrame(rows, columns=["ts", "service", "severity", "template_id", "template", "entity_id"])
    ev["event_id"] = [f"openstack:abnormal:{i}" for i in range(len(ev))]
    for c in ("host", "rack", "midplane", "component", "latency_ms"):
        ev[c] = None
    ev["severity"] = ev["severity"].astype("int8")
    a = pd.DataFrame([{"anomaly_id": "OS-A1", "scope": "entity", "scope_value": "vm-1", "start": T0, "end": T0 + pd.Timedelta(minutes=1),
                       "severity": "High", "signal": "duration:spawn", "explanation": "VM took 50s to spawn",
                       "evidence_event_ids": json.dumps(["openstack:abnormal:5"])}])
    a["evidence"] = a["evidence_event_ids"].map(json.loads)
    ents = pd.DataFrame([{"entity_id": "vm-1", "f_spawn_z": 49.8, "f_spawn_s": 50.7, "f_build_z": 40.0}])
    inc = root_cause.build(a, ev, "full", Topology(None), S, ents)
    assert inc["root_causes"][0]["evidence_event_ids"][0] == "openstack:abnormal:5"     # "Took 50 s to spawn"
    assert inc["evidence_strength"] == "phase"
    assert inc["phases"][0]["phase"] == "spawn"
