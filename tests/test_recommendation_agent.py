"""Tests for the Recommendation Agent (python -m pytest -q tests). Small synthetic logs, no real data needed."""
import json

import numpy as np
import pandas as pd
import pytest

from backend.agents.recommendation_agent import RecommendationAgent, top_actions
from backend.config import schema
from backend.recommendation import playbook as pb
from backend.recommendation.evidence import EventIndex, History
from backend.recommendation.inputs import load_rca
from backend.recommendation.recommendation_table import check, ensure_registered
from backend.recommendation.recommender import Recommender, Trigger, anomaly_triggers, prediction_triggers

ensure_registered()      # the `recommendations` table, until it is pasted into schema.py

T0 = pd.Timestamp("2005-06-01")


def _events(rows, ds="bgl"):
    """rows: (seconds, message, host, severity[, entity_id])"""
    out = []
    for i, r in enumerate(rows):
        s, msg, host, sev = r[:4]
        out.append({"event_id": f"{ds}:f:{i}", "ts": T0 + pd.Timedelta(seconds=s), "service": "KERNEL",
                    "host": host, "rack": host.split("-")[0] if host else None,
                    "midplane": "-".join(host.split("-")[:2]) if host else None, "severity": sev, "message": msg,
                    "entity_id": r[4] if len(r) > 4 else None})
    return pd.DataFrame(out)


def _rcm(df, ds="bgl", incidents=None, preds=None, topo=None):
    ix = EventIndex(df, ds)
    return ix, Recommender(ix, ds, History(incidents, ds), preds, topo)


def _trig(start=0, end=600, sev="High", signal="fatal_events", tid="BGL-A00001", scope="all", value="ALL", **kw):
    return Trigger("anomaly", tid, scope, value, T0 + pd.Timedelta(seconds=start), T0 + pd.Timedelta(seconds=end),
                   T0 + pd.Timedelta(seconds=end), sev, signal, **kw)


def _incidents(rows):
    """rows: (start_s, end_s, label_type)"""
    return pd.DataFrame([{"incident_id": f"I{i}", "dataset": "bgl", "start": T0 + pd.Timedelta(seconds=a),
                          "end": T0 + pd.Timedelta(seconds=b), "services": "[]", "label_type": lt, "n_events": 5}
                         for i, (a, b, lt) in enumerate(rows)])


# ---------------------------------------------------------------- playbook
def test_playbook_is_valid_and_check_catches_mistakes(monkeypatch):
    assert pb.check() == []
    bad = pb.Rule("x.bad", "bgl", "c", "t", message="(unclosed", actions=[pb.A("reboot_all", "{nonsense}", "-")])
    monkeypatch.setattr(pb, "RULES", pb.RULES + [bad])
    msg = " ".join(pb.check())
    assert "bad regex" in msg and "action type" in msg and "nonsense" in msg


def test_messages_match_the_right_fault_and_routine_lines_do_not():
    m = ["machine check interrupt", "machine check enable..............0", "Lustre mount FAILED : 1 : point /p/gb1",
         "data TLB error interrupt", "nothing to see"]
    rules = pb.rules_for("bgl")
    got = [rules[i].category if i >= 0 else None for i in pb.match_messages(m, "bgl")]
    assert got == ["hardware_memory_error", None, "filesystem_mount_failure", "memory_address_fault", None]


# ---------------------------------------------------------------- diagnosis + actions
def test_one_node_gets_node_action_many_nodes_get_shared_cause():
    one = _events([(s, "data TLB error interrupt", "R01-M0-N0-C:J02-U01", 4) for s in range(0, 300, 10)])
    _, r = _rcm(one)
    rows = r.recommend(_trig())
    assert rows[0]["category"] == "memory_address_fault" and rows[0]["target"] == "R01-M0-N0-C:J02-U01"
    assert "Drain R01-M0-N0-C:J02-U01" in rows[0]["action"] and rows[0]["approval_required"]
    many = _events([(s, "data TLB error interrupt", f"R{s % 7:02d}-M0-N0-C:J02-U{s % 9:02d}", 4) for s in range(0, 300, 5)])
    _, r = _rcm(many)
    rows = r.recommend(_trig())
    assert "check the job" in rows[0]["action"] and not rows[0]["approval_required"]
    assert not any("Drain" in x["action"] for x in rows)


def test_rows_follow_schema_and_cite_real_events():
    df = _events([(s, "Lustre mount FAILED : 1 : point /p/gb1", "R02-M1-N4-I:J18-U01", 4) for s in range(0, 300, 30)])
    ix, r = _rcm(df)
    rec = pd.DataFrame(r.recommend(_trig()))
    schema.validate(schema.conform(rec, "recommendations"), "recommendations")
    cited = {e for s in rec["evidence_event_ids"] for e in json.loads(s)}
    assert cited and cited <= set(ix.event_id)
    assert list(rec["rank"]) == list(range(1, len(rec) + 1)) and rec["priority_score"].is_monotonic_decreasing


def test_schema_rejects_bad_recommendations():
    df = _events([(s, "Lustre mount FAILED", "R02-M1-N4-I:J18-U01", 4) for s in range(0, 100, 10)])
    _, r = _rcm(df)
    rec = pd.DataFrame(r.recommend(_trig()))
    with pytest.raises(ValueError) as e:
        schema.validate(schema.conform(rec.assign(priority="Urgent"), "recommendations"), "recommendations")
    assert "priority" in str(e.value)
    assert check(rec) == [] and "cite no evidence" in check(rec.assign(evidence_event_ids="[]"))[0]


def test_unknown_error_burst_is_generic_and_low_confidence():
    df = _events([(s, "something odd happened", "R03-M0-N0-C:J02-U01", 4) for s in range(0, 300, 10)])
    _, r = _rcm(df)
    row = r.recommend(_trig(evidence=["bgl:f:0"]))[0]
    assert row["category"] == "unclassified_error_burst" and row["confidence"] < 0.3


def test_no_evidence_means_no_recommendation():
    df = _events([(5000, "data TLB error interrupt", "R01-M0-N0-C:J02-U01", 4)])   # nothing in the window
    _, r = _rcm(df)
    assert r.recommend(_trig(0, 600)) == []


# ---------------------------------------------------------------- learning from the past only
def test_precision_is_learned_only_before_the_cut():
    df = _events([(s, "data TLB error interrupt", "R01-M0-N0-C:J02-U01", 4) for s in range(0, 40000, 100)])
    inc = _incidents([(0, 50, "KERNDTLB"), (20000, 20500, "KERNDTLB")])
    _, r = _rcm(df, incidents=inc)
    trig = [_trig(0, 600, tid="A1"), _trig(10000, 10600, tid="A2"), _trig(20000, 20600, tid="A3")]
    r.learn(trig, inc, cut=T0 + pd.Timedelta(seconds=15000))
    assert r.precision["bgl.memory_tlb"] == {"hits": 1, "n": 2}      # A3 is after the cut: not used


def test_recovery_uses_only_incidents_that_ended_before():
    inc = _incidents([(0, 600, "KERNDTLB"), (1000, 1600, "KERNDTLB"), (2000, 2600, "KERNDTLB"), (9000, 99000, "KERNDTLB")])
    h = History(inc, "bgl")
    assert h.recovery("memory_address_fault", T0 + pd.Timedelta(seconds=5000))["median"] == 600
    assert h.recovery("memory_address_fault", T0 + pd.Timedelta(seconds=500))["n"] == 0


# ---------------------------------------------------------------- OpenStack
def _vm_events(vm, t, image_s):
    return [(t, f"[instance: {vm}] Attempting claim", None, 0, vm), (t + 1, f"[instance: {vm}] Claim successful", None, 0, vm),
            (t + 2, f"[instance: {vm}] Creating image", None, 0, vm),
            (t + 2 + image_s, f"[instance: {vm}] VM Started (Lifecycle Event)", None, 0, vm),
            (t + 4 + image_s, f"[instance: {vm}] Instance spawned successfully.", None, 0, vm),
            (t + 3, "Unknown base file: /var/lib/nova/instances/_base/abc", None, 1, vm)]


def test_slow_vm_names_the_slow_step_and_routine_warnings_do_not_win():
    rows = [r for i in range(25) for r in _vm_events(f"vm{i:02d}", i * 100, 10)] + _vm_events("slowvm", 5000, 40)
    df = _events(rows, "openstack")
    _, r = _rcm(df, "openstack", topo={"nova-compute": ["cp-1"]})
    t = Trigger("anomaly", "OS-A1", "entity", "slowvm", T0 + pd.Timedelta(seconds=5000), T0 + pd.Timedelta(seconds=5046),
                T0 + pd.Timedelta(seconds=5046), "High", "duration:spawn", ["openstack:f:150"])
    rec = r.recommend(t)
    assert rec[0]["category"] == "slow_vm_spawn" and "40.0s creating its image (typical 10.0s)" in rec[0]["action"]
    assert rec[0]["target"] == "cp-1 (VM slowvm)"


# ---------------------------------------------------------------- predictions (Incident Prediction Agent)
def _preds(levels, scope="rack", value="R01", start_s=0, step_s=300):
    return pd.DataFrame([{"dataset": "bgl", "scope": scope, "scope_value": value, "as_of": T0 + pd.Timedelta(seconds=start_s + i * step_s),
                          "horizon_s": 1800, "risk_score": {"Low": 0.1, "Medium": 0.5, "High": 0.9}[lv], "risk_level": lv,
                          "time_to_failure_s": None, "model": "m", "top_factors": json.dumps([{"feature": "n_fatal"}]),
                          "evidence_event_ids": json.dumps(["bgl:f:0"])} for i, lv in enumerate(levels)])


def test_prediction_episodes_become_one_preventive_trigger_each():
    trig = prediction_triggers(_preds(["Low", "Medium", "High", "Low", "Medium"]), "bgl")
    assert [(t.severity, t.signal) for t in trig] == [("High", "predicted_risk"), ("Medium", "predicted_risk")]
    df = _events([(s, "ordinary line", "R01-M0-N0-C:J02-U01", 0) for s in range(0, 3000, 60)])
    _, r = _rcm(df)
    row = r.recommend(trig[0])[0]
    assert row["source_kind"] == "prediction" and row["action_type"] == "prevent" and "Predicted High risk" in row["reason"]


def test_a_foreseen_anomaly_gets_more_urgent():
    df = _events([(s, "something odd happened", "R01-M0-N0-C:J02-U01", 4) for s in range(1000, 1300, 10)])
    t = _trig(1000, 1300, sev="Low", scope="rack", value="R01", evidence=["bgl:f:0"])
    _, plain = _rcm(df)
    _, warned = _rcm(df, preds=_preds(["High"], start_s=600))
    assert warned.urgency(t)[0] > plain.urgency(t)[0] and "Predicted High risk" in warned.urgency(t)[1]


# ---------------------------------------------------------------- agent end to end
def test_agent_end_to_end_writes_schema_tables(tmp_path):
    rows = [(s, "data TLB error interrupt", "R01-M0-N0-C:J02-U01", 4) for s in range(0, 3000, 20)]
    ev = _events(rows)
    ev_file = tmp_path / "events.parquet"
    ev.assign(severity=ev["severity"].astype("int8")).to_parquet(ev_file)
    anoms = pd.DataFrame([{"anomaly_id": f"BGL-A{i:05d}", "dataset": "bgl", "scope": "all", "scope_value": "ALL",
                           "start": T0 + pd.Timedelta(seconds=600 * i), "end": T0 + pd.Timedelta(seconds=600 * i + 300),
                           "detector": "robust_z", "signal": "fatal_events", "score": 5.0, "severity": "High",
                           "is_transient": False, "evidence_event_ids": json.dumps([f"bgl:f:{30 * i}"]),
                           "explanation": "x"} for i in range(5)])
    schema.write(anoms, "anomalies", tmp_path / "anomalies.parquet")
    r = RecommendationAgent().analyze("bgl", out_dir=tmp_path, events=ev_file)
    rec = pd.read_parquet(tmp_path / "recommendations.parquet")
    schema.validate(rec, "recommendations")
    assert r["counts"]["anomalies"] == 5 and rec["source_id"].nunique() == 5 and r["top_actions"]
    assert r["evidence_check"]["missing_from_events"] == 0
    assert (tmp_path / "recommendation_report.json").exists() and (tmp_path / "recommendation_summary.md").exists()
    assert top_actions(rec)[0]["sources"] == 5                       # same action on 5 anomalies listed once


def test_rca_incident_is_linked_and_explained(tmp_path):
    pd.DataFrame({"rca_id": ["BGL-C0001"], "anomaly_ids": [json.dumps(["A1", "A2"])], "top_cause": ["KERNEL"],
                  "top_cause_location": ["midplane R01-M0"], "confidence": ["High"], "evidence_strength": ["errors"],
                  "suspected_dependencies": [json.dumps(["HARDWARE"])], "f_gt_incident_ids": ["[]"]}
                 ).to_parquet(tmp_path / "rca.parquet")
    links, notes = load_rca("bgl", tmp_path)
    assert set(links) == {"A1", "A2"} and links["A1"]["rca_id"] == "BGL-C0001" and not notes
    anoms = pd.DataFrame([{"anomaly_id": "A1", "scope": "all", "scope_value": "ALL", "start": T0, "end": T0 + pd.Timedelta("10min"),
                           "severity": "High", "signal": "fatal_events", "evidence_event_ids": '["bgl:f:0"]'}])
    t = anomaly_triggers(anoms, links)[0]
    df = _events([(s, "something odd happened", "R01-M0-N0-C:J02-U01", 4) for s in range(0, 300, 10)])
    row = _rcm(df)[1].recommend(t)[0]
    assert row["incident_id"] == "BGL-C0001" and "root cause KERNEL at midplane R01-M0" in row["reason"]
    assert "also check HARDWARE" in row["reason"] and row["target"] == "R01-M0"     # generic rule acts where RCA pins it
    pd.DataFrame({"other": [1]}).to_parquet(tmp_path / "rca.parquet")
    assert load_rca("bgl", tmp_path)[0] == {} and "ignored" in load_rca("bgl", tmp_path)[1][0]


def test_run_reports_errors_instead_of_crashing():
    out = RecommendationAgent().run({"dataset": "no_such_dataset", "errors": ["earlier"]})
    assert out["errors"][0] == "earlier" and "recommendation[no_such_dataset]" in out["errors"][1]


def test_predictions_are_used_only_when_they_beat_the_baselines(tmp_path):
    from backend.recommendation.inputs import load_predictions, prediction_skill
    _preds(["High"]).to_parquet(tmp_path / "predictions.parquet")
    good = {"status": "SUCCESS", "test_metrics": {"pr_auc": 0.10},
            "test_baselines": {"chance_pr_auc (= positive rate)": 0.01, "component_base_rate_pr_auc": 0.03}}
    weak = {**good, "test_metrics": {"pr_auc": 0.037}}                  # BGL today: barely above the base rate
    assert prediction_skill(good, 1.25)[0] and not prediction_skill(weak, 1.25)[0]
    assert load_predictions("bgl", tmp_path)[0] is None                 # no report: skill unknown -> not used
    (tmp_path / "prediction_report.json").write_text(json.dumps(good))
    assert load_predictions("bgl", tmp_path)[0] is not None
    (tmp_path / "prediction_report.json").write_text(json.dumps(weak))
    df, why = load_predictions("bgl", tmp_path)
    assert df is None and "ignored" in why and load_predictions("bgl", tmp_path, "always")[0] is not None
