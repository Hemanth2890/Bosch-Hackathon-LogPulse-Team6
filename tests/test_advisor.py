"""Advisor: the LLM only parses the question and words the answer; the orchestrator's evidence
collector decides what is true. These tests use a fake LLM, so they need no key and no network."""
from __future__ import annotations

import pytest

from backend.advisor.agent import Advisor, AdvisorError, rule_parse, template_answer
from backend.orchestration.evidence import PUBLISHED, Plan, Source, gather

needs_bgl = pytest.mark.skipif(not (PUBLISHED / "bgl").exists(), reason="published BGL results not present")
S = {"model": "fake", "fallback_model": None, "temperature": 0, "timeout_s": 1}


class FakeLLM:
    used = "fake"

    def __init__(self, plan=None, answer="", fail_parse=False, fail_word=False):
        self.plan, self.answer, self.fail_parse, self.fail_word = plan, answer, fail_parse, fail_word
        self.worded_with = None

    def parse(self, question, dataset):
        if self.fail_parse:
            raise AdvisorError("quota")
        return self.plan

    def word(self, question, bundle):
        if self.fail_word:
            raise AdvisorError("quota")
        self.worded_with = bundle
        return self.answer


# ---------------------------------------------------------------- rule parser (no LLM)
def test_rule_parse_id_sets_dataset_and_intent():
    p = rule_parse("Explain incident OPENSTACK-C0002", "bgl")
    assert p["dataset"] == "openstack" and p["item_id"] == "OPENSTACK-C0002" and p["intent"] == "explain"


def test_rule_parse_dates_component_and_define():
    p = rule_parse("Why did the compute card crash on 5 December on R63?", "bgl")
    assert p["time_from"] == "2005-12-05" and p["component"] == "R63" and p["intent"] == "explain"
    assert rule_parse("What is Isolation Forest?", "bgl")["intent"] == "define"
    assert rule_parse("How good is the prediction agent?", "bgl")["agent"] == "prediction"


def test_template_handles_empty_bundle():
    assert "Nothing matched" in template_answer({})


# ---------------------------------------------------------------- evidence + advisor on published results
@needs_bgl
def test_gather_explains_incident_with_chain_and_heatmaps():
    b = gather(Source.published("bgl"), Plan.from_dict({"dataset": "bgl", "intent": "explain", "item_id": "BGL-C1197"}))
    e = b["explanation"]
    assert e["incident"]["id"] == "BGL-C1197"
    agents = [c["agent"] for c in e["reason_chain"]]
    assert agents[0] == "Log Analysis" and "Correlation" in agents
    assert {h["id"] for h in e["heatmaps"]} >= {"root_cause", "messages"}
    for h in e["heatmaps"]:
        assert len(h["values"]) == len(h["rows"]) and all(len(r) == len(h["cols"]) for r in h["values"])


@needs_bgl
def test_advisor_without_llm_uses_rules_and_template():
    adv = Advisor(S)
    adv._llm_error = "no key"
    r = adv.ask("Explain incident BGL-C1197", "bgl")
    assert r["parsed_by"] == "rules" and r["worded_by"] == "template"
    assert "BGL-C1197" in r["answer"]


@needs_bgl
def test_llm_plan_routes_to_orchestrator_evidence():
    llm = FakeLLM(plan={"dataset": "bgl", "intent": "explain", "item_id": "BGL-C1197"}, answer="Incident BGL-C1197 was a kernel crash.")
    r = Advisor(S, llm=llm).ask("why did it crash?", "bgl")
    assert r["parsed_by"] == "LLM (fake)" and r["worded_by"] == "LLM (fake)"
    assert llm.worded_with["explanation"]["incident"]["id"] == "BGL-C1197"     # the LLM words only the gathered evidence
    assert r["answer"] == "Incident BGL-C1197 was a kernel crash."


@needs_bgl
def test_invented_id_falls_back_to_template():
    llm = FakeLLM(plan={"dataset": "bgl", "intent": "explain", "item_id": "BGL-C1197"}, answer="Caused by BGL-C9999.")
    r = Advisor(S, llm=llm).ask("why?", "bgl")
    assert r["worded_by"] == "template" and "BGL-C9999" not in r["answer"]
    assert any("not in the evidence" in n for n in r["notes"])


@needs_bgl
def test_llm_failures_fall_back_to_rules():
    llm = FakeLLM(fail_parse=True, fail_word=True)
    r = Advisor(S, llm=llm).ask("Explain incident BGL-C1197", "bgl")
    assert r["parsed_by"] == "rules" and r["worded_by"] == "template" and len(r["notes"]) == 2


@needs_bgl
def test_bad_item_id_from_llm_is_dropped():
    llm = FakeLLM(plan={"dataset": "bgl", "intent": "summary", "item_id": "drop table"}, answer="ok")
    r = Advisor(S, llm=llm).ask("summary", "bgl")
    assert r["plan"].get("item_id") in (None, "")
