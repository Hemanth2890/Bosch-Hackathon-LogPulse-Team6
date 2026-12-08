"""Orchestrator (backend/orchestration/orchestrator.py): order, blocking, retries, contract and hand-off checks.

Every agent is replaced by a fake that writes minimal schema-valid files into a temporary folder, so these
tests never touch data/processed/ or data/published/.
"""
import json
import os
import time
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pytest

from backend.config import OUT, schema
from backend.orchestration import orchestrator as orch
from integration.reports.common import Ctx
from integration.reports.contract import empty_report, validate

DS = "toy"


def fake(table: str, **over) -> pd.DataFrame:
    """One schema-valid row of `table`, built from schema.TABLES and schema.ENUMS."""
    row = {}
    for name, typ, _ in schema.TABLES[table]:
        if pa.types.is_string(typ) or pa.types.is_large_string(typ):
            v = "x"
        elif pa.types.is_timestamp(typ):
            v = pd.Timestamp("2005-06-01")
        elif pa.types.is_floating(typ):
            v = 1.0
        elif pa.types.is_integer(typ):
            v = 1
        elif pa.types.is_boolean(typ):
            v = False
        else:
            v = None
        allowed = schema.ENUMS.get((table, name))
        row[name] = allowed[0] if allowed else v
    row.update(over)
    return pd.DataFrame([row])


def dod(passed=3, fail=0):
    return {"definition_of_done": {"summary": {"Pass": passed, "Fail": fail, "Unverified": 0}, "checks": []}}


def writers(tmp_path, calls: list, rca_cites="A1"):
    d = tmp_path / DS

    def la(ds, mem):
        calls.append("log_analysis")
        d.mkdir(parents=True, exist_ok=True)
        fake("windows").to_parquet(d / "windows.parquet")
        fake("anomalies", anomaly_id="A1").to_parquet(d / "anomalies.parquet")
        (d / "summary.json").write_text(json.dumps(dod()))
        return {"detection": {"anomalies": 1}}

    def corr(ds, mem):
        calls.append("correlation")
        fake("rca", rca_id="C1", anomaly_ids=json.dumps([rca_cites])).to_parquet(d / "rca.parquet")
        (d / "rca_report.json").write_text(json.dumps(dod(fail=1)))
        return {"counts": {"incidents": 1}}

    def pred(ds, mem):
        calls.append("prediction")
        (d / "prediction_report.json").write_text(json.dumps({"status": "SKIPPED", "reason": "no incidents", **dod()}))
        return {"status": "SKIPPED"}

    def rec(ds, mem):
        calls.append("recommendation")
        fake("recommendations", rec_id="A1-R1", source_kind="anomaly", source_id="A1",
             incident_id="C1").to_parquet(d / "recommendations.parquet")
        (d / "recommendation_report.json").write_text(json.dumps(dod()))
        return {"counts": {"recommendations": 1}}

    def pub(ds, mem):
        calls.append("publish")
        return {}

    def rep(ds, mem):
        calls.append("reports")
        return {}

    return {"log_analysis": la, "correlation": corr, "prediction": pred, "recommendation": rec,
            "publish": pub, "reports": rep}


def make(tmp_path, calls, **kw):
    runners = writers(tmp_path, calls, **{k: kw.pop(k) for k in ("rca_cites",) if k in kw})
    runners.update(kw.pop("runners", {}))
    return orch.Orchestrator(runners=runners, out_dir=tmp_path, published_dir=tmp_path / "published",
                             retry_pause_s=0, **kw)


@pytest.mark.parametrize("use_langgraph", [True, False])
def test_runs_every_step_in_order_and_checks_pass(tmp_path, use_langgraph):
    calls = []
    r = make(tmp_path, calls, use_langgraph=use_langgraph).run(DS)
    assert calls == [s.id for s in orch.STEPS if s.id != "context"]      # the context step runs for real
    assert r["status"] == "ok" and all(s["status"] == "ok" for s in r["steps"]), r["steps"]
    assert r["definition_of_done"]["summary"]["Fail"] == 0, r["definition_of_done"]["checks"]
    corr = next(s for s in r["steps"] if s["id"] == "correlation")
    assert corr["warnings"] and "1 Fail" in corr["warnings"][0]          # an agent's Fail is reported, not a stop
    assert (tmp_path / DS / orch.AUDIT_FILE).exists() and (tmp_path / orch.HISTORY.name).exists()


def test_langgraph_engine_is_used_when_installed(tmp_path):
    pytest.importorskip("langgraph")
    assert make(tmp_path, [], publish=False).run(DS)["engine"] == "langgraph"


def test_failed_upstream_blocks_dependents_and_is_not_retried(tmp_path):
    calls = []

    def broken(ds, mem):
        calls.append("correlation")
        raise ValueError("bad grouping")

    r = make(tmp_path, calls, runners={"correlation": broken}).run(DS)
    st = {s["id"]: s for s in r["steps"]}
    assert st["correlation"]["status"] == "failed" and st["correlation"]["attempts"] == 1
    assert "not a transient error" in st["correlation"]["recovery"]
    assert st["recommendation"]["status"] == "skipped" and "recommendation" not in calls
    assert st["prediction"]["status"] == "ok" and st["publish"]["status"] == "ok"
    assert r["status"] == "partial"
    checks = {c["check"]: c["status"] for c in r["definition_of_done"]["checks"]}
    assert checks["No agent ran after its upstream failed"] == "Pass"


def test_log_analysis_failure_fails_the_run(tmp_path):
    def broken(ds, mem):
        raise FileNotFoundError("no events")

    r = make(tmp_path, [], runners={"log_analysis": broken}, publish=False).run(DS)
    assert r["status"] == "failed"
    assert [s["status"] for s in r["steps"]] == ["failed", "skipped", "skipped", "skipped", "skipped"]


def test_transient_error_is_retried_once_and_recovers(tmp_path):
    calls = []
    good = writers(tmp_path, calls)["prediction"]
    tries = {"n": 0}

    def flaky(ds, mem):
        tries["n"] += 1
        if tries["n"] == 1:
            raise PermissionError("file is locked by another process")
        return good(ds, mem)

    r = make(tmp_path, calls, runners={"prediction": flaky}, publish=False).run(DS)
    p = next(s for s in r["steps"] if s["id"] == "prediction")
    assert p["status"] == "ok" and p["attempts"] == 2 and p["recovery"].startswith("recovered")
    assert r["status"] == "ok"


def test_transient_error_escalates_after_the_retry_limit(tmp_path):
    tries = {"n": 0}

    def locked(ds, mem):
        tries["n"] += 1
        raise TimeoutError("still locked")

    r = make(tmp_path, [], runners={"prediction": locked}, publish=False).run(DS)
    p = next(s for s in r["steps"] if s["id"] == "prediction")
    assert tries["n"] == orch.MAX_ATTEMPTS and p["status"] == "failed" and p["recovery"].startswith("escalated")


def test_error_reported_by_an_agent_node_keeps_its_type():
    assert orch.AgentFailed("correlation[bgl]: KeyError: 'rack'").kind == "KeyError"
    assert orch.error_kind(orch.AgentFailed("prediction[bgl]: PermissionError: locked")) == "PermissionError"


def test_stale_output_from_an_earlier_run_fails_the_contract(tmp_path):
    calls = []
    make(tmp_path, calls, publish=False).run(DS)                      # first run leaves rca.parquet behind
    old = time.time() - 3600
    for f in ("rca.parquet", "rca_report.json"):
        os.utime(tmp_path / DS / f, (old, old))

    def did_nothing(ds, mem):
        return {}

    r = make(tmp_path, [], runners={"correlation": did_nothing}, publish=False).run(DS)
    c = next(s for s in r["steps"] if s["id"] == "correlation")
    assert c["status"] == "failed" and any("stale" in p for p in c["problems"])
    assert next(s for s in r["steps"] if s["id"] == "recommendation")["status"] == "skipped"


def test_schema_violation_fails_the_contract(tmp_path):
    def bad_windows(ds, mem):
        d = tmp_path / DS
        d.mkdir(parents=True, exist_ok=True)
        fake("windows").drop(columns=["window_start"]).to_parquet(d / "windows.parquet")
        fake("anomalies", anomaly_id="A1").to_parquet(d / "anomalies.parquet")
        (d / "summary.json").write_text(json.dumps(dod()))
        return {}

    r = make(tmp_path, [], runners={"log_analysis": bad_windows}, publish=False).run(DS)
    la = r["steps"][0]
    assert la["status"] == "failed" and any("window_start" in p for p in la["problems"])


def test_handoff_to_a_missing_anomaly_fails(tmp_path):
    r = make(tmp_path, [], rca_cites="A999", publish=False).run(DS)
    c = next(s for s in r["steps"] if s["id"] == "correlation")
    assert c["status"] == "failed" and "anomaly_ids" in c["problems"][0]
    checks = {x["check"]: x["status"] for x in r["definition_of_done"]["checks"]}
    assert checks["Hand-offs: ids cited from an upstream agent exist there"] == "Fail"


def test_from_step_reuses_earlier_outputs_without_running_them(tmp_path):
    make(tmp_path, [], publish=False).run(DS)
    calls = []
    r = make(tmp_path, calls, start_from="recommendation", publish=False).run(DS)
    assert calls == ["recommendation"]
    assert [s["status"] for s in r["steps"]] == ["reused", "reused", "reused", "ok", "ok"] and r["status"] == "ok"


def test_audit_trail_has_no_local_folder(tmp_path):
    def leaky(ds, mem):
        raise ValueError(f"cannot read {orch.ROOT / 'events_bgl.parquet'}")

    make(tmp_path, [], runners={"log_analysis": leaky}, publish=False).run(DS)
    text = (tmp_path / DS / orch.AUDIT_FILE).read_text()
    assert str(orch.ROOT) not in text and json.dumps(str(orch.ROOT))[1:-1] not in text
    assert "events_bgl.parquet" in text


def test_unknown_from_step_is_rejected():
    with pytest.raises(ValueError):
        orch.Orchestrator(start_from="advisor")


def test_report_adapter_follows_the_web_contract(tmp_path):
    from integration.reports.agents import orchestrator as adapter

    def broken(ds, mem):
        raise ValueError("bad grouping")

    make(tmp_path, [], runners={"correlation": broken}).run(DS)
    body = adapter.build(Ctx(DS, tmp_path / DS))
    rep = {**empty_report({"id": "orchestrator", "order": 0, "name": "Orchestrator", "short": "O", "role": "r"}, DS, "ok"), **body}
    assert validate(rep) == []
    status = {c["name"].split(":")[0]: c["status"] for c in body["checks"]}
    assert status["Correlation / Root-cause Agent"] == "fail" and status["Recommendation Agent"] == "warn"
    assert body["findings"]["count"] == len(orch.STEPS)


@pytest.mark.skipif(not (OUT / "openstack" / "recommendations.parquet").exists(), reason="agents not run locally")
def test_real_openstack_outputs_meet_the_contract():
    for step in orch.STEPS:
        if step.outputs:
            problems, _ = orch.verify(step, "openstack", None)
            assert problems == [], (step.id, problems)


def test_llm_context_is_self_contained_and_follows_the_run(tmp_path):
    r = make(tmp_path, []).run(DS)
    ctx = json.loads((tmp_path / DS / "llm_context.json").read_text())
    assert ctx["contract"] == "llm-context/1" and "Cite the ids" in ctx["instructions"]
    assert ctx["run"]["status"] == r["status"] == "ok" and ctx["run"]["definition_of_done"]["Fail"] == 0
    assert [s["id"] for s in ctx["run"]["steps"]] == [s.id for s in orch.STEPS]
    f = ctx["findings"]
    assert f["top_anomalies"][0]["anomaly_id"] == "A1" and f["top_incidents"][0]["rca_id"] == "C1"
    assert f["top_actions"][0]["rec_id"] == "A1-R1" and f["top_actions"][0]["incident_id"] == "C1"
    assert set(ctx["id_guide"]) >= {"event_id", "anomaly_id", "rca_id", "rec_id"}
    assert {"log_analysis", "correlation", "prediction", "recommendation", "advisor"} <= set(ctx["agents"])
    assert ctx["size"]["approx_tokens"] > 0
    md = (tmp_path / DS / "llm_context.md").read_text()
    assert md.startswith("# LogPulse context") and "A1-R1" in md
    assert (tmp_path / "published" / DS / "llm_context.json").exists()          # copied when the run published
    assert r["results"]["context"]["context"]["findings"]["top_actions"]          # also in the graph's final state


def broken(ds, mem):
    raise ValueError("bad grouping")


def test_each_agent_that_passes_saves_its_last_good_output(tmp_path):
    r = make(tmp_path, [], publish=False).run(DS)
    steps = {s["id"]: s for s in r["steps"]}
    for agent in orch.LAST_GOOD_AGENTS:
        part = json.loads((tmp_path / DS / "last_good" / f"{agent}.json").read_text())
        assert part["run_id"] == r["run_id"] and steps[agent]["last_good_saved"]
    assert json.loads((tmp_path / DS / "last_good" / "correlation.json").read_text())["cited_anomalies"] == ["A1"]


def test_llm_context_uses_the_last_good_output_of_an_agent_that_failed(tmp_path):
    first = make(tmp_path, [], publish=False).run(DS)
    r = make(tmp_path, [], runners={"correlation": broken}, publish=False).run(DS)
    ctx = json.loads((tmp_path / DS / "llm_context.json").read_text())
    f, fb = ctx["findings"], ctx["fallbacks"]
    assert f["top_incidents"][0]["rca_id"] == "C1" and f["top_actions"][0]["rec_id"] == "A1-R1"
    assert fb["correlation"]["used"] and fb["correlation"]["from_run"] == first["run_id"] != r["run_id"]
    assert fb["correlation"]["status_this_run"] == "failed" and fb["recommendation"]["status_this_run"] == "skipped"
    assert fb["correlation"]["anomaly_ids_still_present"] == "1 of 1"
    checks = {c["check"]: c["evidence"] for c in r["definition_of_done"]["checks"]}
    assert "correlation" not in checks["Every agent's outputs are fresh and pass schema.validate"]   # it crashed: nothing checked
    assert "prediction" not in fb                                                # it passed: this run's output
    assert ctx["agents"]["correlation"]["fallback"]["from_run"] == first["run_id"]
    assert ctx["agents"]["correlation"]["status_this_run"] == "failed"
    md = (tmp_path / DS / "llm_context.md").read_text()
    assert f"FROM AN EARLIER RUN: {first['run_id']}" in md
    c = {s["id"]: s for s in r["steps"]}["context"]
    assert c["fallbacks"] == {"correlation": first["run_id"], "recommendation": first["run_id"]}
    assert any("last good output" in w for w in c["warnings"])
    assert not (tmp_path / "published" / DS).exists()                            # --no-publish: nothing published


def test_last_good_output_says_when_its_anomalies_are_gone(tmp_path):
    make(tmp_path, [], publish=False).run(DS)

    def la_new_ids(ds, mem):                                                     # this run finds different anomalies
        d = tmp_path / DS
        fake("windows").to_parquet(d / "windows.parquet")
        fake("anomalies", anomaly_id="A2").to_parquet(d / "anomalies.parquet")
        (d / "summary.json").write_text(json.dumps(dod()))
        return {}

    make(tmp_path, [], runners={"log_analysis": la_new_ids, "correlation": broken}, publish=False).run(DS)
    ctx = json.loads((tmp_path / DS / "llm_context.json").read_text())
    assert ctx["fallbacks"]["correlation"]["anomaly_ids_still_present"] == "0 of 1"


def test_llm_context_leaves_out_an_agent_that_never_passed(tmp_path):
    r = make(tmp_path, [], runners={"correlation": broken}, publish=False).run(DS)
    ctx = json.loads((tmp_path / DS / "llm_context.json").read_text())
    assert "top_incidents" not in ctx["findings"] and "top_actions" not in ctx["findings"]
    assert "top_anomalies" in ctx["findings"]
    assert ctx["fallbacks"]["correlation"]["used"] is False and ctx["fallbacks"]["recommendation"]["used"] is False
    assert {s["id"]: s for s in r["steps"]}["context"]["fallbacks"] == {"correlation": None, "recommendation": None}


def test_failing_to_save_the_last_good_output_does_not_fail_the_agent(tmp_path, monkeypatch):
    from backend.orchestration import llm_context

    def full_disk(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(llm_context, "save_last_good", full_disk)
    r = make(tmp_path, [], publish=False).run(DS)
    corr = {s["id"]: s for s in r["steps"]}["correlation"]
    assert corr["status"] == "ok" and any("could not save its last good output" in w for w in corr["warnings"])
