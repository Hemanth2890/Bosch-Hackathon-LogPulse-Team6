"""The agent-report contract that the web frontend reads (integration/reports/)."""
import json

import pandas as pd
import pytest

from integration.reports import contract
from integration.reports.__main__ import publish_dataset
from integration.reports.common import PROCESSED, Ctx
from integration.reports.registry import AGENTS


def test_verdict_rules():
    assert contract.verdict(0.86, 0.275)[0] == "pass"                       # 3x the baseline
    assert contract.verdict(0.0367, 0.035)[0] == "weak"                     # beats it, by 5%
    assert contract.verdict(0.877, 0.898)[0] == "fail"                      # worse than chance
    assert contract.verdict(5.03, 9.22, higher_is_better=False)[0] == "pass"
    assert contract.verdict(0.5, None)[0] == "info"
    assert contract.verdict(None, 0.5)[0] == "missing"


def test_pct_gain_of_ten_points_is_a_pass_but_not_for_other_scales():
    assert contract.test("a", "A", "?", 0.70, 0.60, fmt="pct")["verdict"] == "pass"       # +10 points
    assert contract.test("b", "B", "?", 70.0, 60.0, fmt="number")["verdict"] == "weak"    # 1.17x only


def test_registry_entries_are_complete_and_ordered():
    orders = [a["order"] for a in AGENTS]
    assert orders == sorted(orders) and len(set(a["id"] for a in AGENTS)) == len(AGENTS)
    for a in AGENTS:
        assert {"id", "order", "name", "short", "role", "adapter", "tests"} <= a.keys()


def test_missing_outputs_publish_as_not_run(tmp_path):
    ds = "no_such_dataset"
    reports = publish_dataset(ds, {}, tmp_path)
    by = {r["id"]: r["status"] for r in reports}
    assert by["log_analysis"] == "not_run" and by["orchestrator"] == "not_run" and by["advisor"] == "planned"
    idx = json.loads((tmp_path / ds / "agents" / "log_analysis.json").read_text())
    assert contract.validate(idx) == []


def test_adapter_reads_minimal_outputs(tmp_path):
    from integration.reports.agents import recommendation
    (tmp_path / "recommendation_report.json").write_text(json.dumps({
        "counts": {"recommendations": 1}, "evidence_check": {"cited": 1, "missing_from_events": 0, "rows_without_evidence": 0},
        "evaluation": {"diagnosis": {"top1_accuracy": 0.9, "baseline_accuracy": 0.3, "with_known_category": 10}}}))
    pd.DataFrame([{"rec_id": "R1", "priority": "High", "action": "restart", "action_type": "mitigate", "category": "c",
                   "confidence": 0.8, "target": "x", "as_of": pd.Timestamp("2005-06-01"), "source_kind": "anomaly",
                   "source_id": "A1", "incident_id": None, "approval_required": True, "expected_impact": "i",
                   "expected_recovery_s": 60.0, "recovery_basis": "b", "reason": "r", "invalidated_if": "-",
                   "priority_score": 0.5, "evidence_event_ids": '["x:1"]'}]).to_parquet(tmp_path / "recommendations.parquet")
    ctx = Ctx("bgl", tmp_path)
    body = recommendation.build(ctx)
    assert body["tests"][0]["verdict"] == "pass"
    assert body["findings"]["rows"][0]["evidence"] == ["x:1"] and ctx.cited == {"x:1"}


@pytest.mark.skipif(not (PROCESSED / "openstack" / "summary.json").exists(), reason="agents not run locally")
def test_real_outputs_publish_and_follow_the_contract(tmp_path):
    for r in publish_dataset("openstack", {}, tmp_path):
        assert contract.validate(r) == [], r["id"]
        if r["status"] == "ok" and r["id"] != "orchestrator":
            pb = r["playbook"]                                     # every built agent publishes its playbook checks
            assert pb and pb["file"].startswith("playbooks/") and pb["checks"], r["id"]
            assert {c["status"] for c in pb["checks"]} <= {"pass", "fail", "unverified"}
        if r["status"] == "ok" and r.get("findings"):
            rows = json.loads((tmp_path / "openstack" / r["findings"]["file"]).read_text())
            assert len(rows) == r["findings"]["count"]
