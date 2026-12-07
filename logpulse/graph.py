"""LangGraph orchestration of the Day 1 multi-agent pipeline.

    START
      -> plan                      validate the request against the dataset registry
      -> ingest   x N  (Send)      IngestionAgent, one parallel branch per system
      -> severity                  SeverityAgent: joins all branches, trains ONE cross-system model
           | ok      -> analyze x N (Send)
           | failed  -> severity_fallback -> analyze x N   (rule/native severity, run continues)
      -> analyze  x N  (Send)      LogAnalysisAgent, one parallel branch per system
      -> insight                   InsightAgent: findings, reports, Day 2 hand-off
    END

Why a graph and not a script
  * Fan-out / fan-in: per-system work runs in parallel branches (Send), and the severity
    model waits until every system is ingested because it learns across systems.
  * Isolation: each branch catches its own failure; one broken log source is recorded in
    `errors` and the other systems still finish.
  * Conditional routing: if the classifier step fails, the graph re-routes to a rule-based
    fallback instead of stopping.
  * Checkpointing: state is saved after every step (thread_id), so a run can be inspected
    or resumed; the state holds only file paths + small JSON, never DataFrames.
  * Day 2 adds Correlation, Prediction and Advisor as more nodes/edges on the same state.
"""
from __future__ import annotations

import operator
import time
import traceback
from typing import Annotated, Any, TypedDict

import numpy as np
import pandas as pd
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from .agents import PROCESSED, InsightAgent, IngestionAgent, LogAnalysisAgent, SeverityAgent, logs_path
from .registry import load_registry
from .severity import SEV_CLASSES

MIN_PARSE_RATE = 0.90


def merge(a: dict | None, b: dict | None) -> dict:
    return {**(a or {}), **(b or {})}


class Day1State(TypedDict, total=False):
    systems: list[str]
    source: str
    max_lines: int | None
    use_llm: bool
    ingested: Annotated[dict, merge]
    severity: dict
    analyses: Annotated[dict, merge]
    insight: dict
    errors: Annotated[list, operator.add]
    trace: Annotated[list, operator.add]


class SystemTask(TypedDict, total=False):
    system: str
    source: str
    max_lines: int | None


def _step(agent: str, system: str | None, msg: str, t0: float) -> dict:
    return {"agent": agent, "system": system, "message": msg, "seconds": round(time.time() - t0, 2)}


# ---------------------------------------------------------------------------- nodes
def plan(state: Day1State) -> dict:
    t0 = time.time()
    reg = load_registry()
    systems = state.get("systems") or list(reg)
    unknown = [s for s in systems if s not in reg]
    systems = [s for s in systems if s in reg]
    errs = [{"agent": "planner", "system": s, "error": "not in configs/datasets.yaml"} for s in unknown]
    return {"systems": systems, "errors": errs,
            "trace": [_step("planner", None, f"plan: ingest -> severity -> analyze for {', '.join(systems)}", t0)]}


def ingest_node(task: SystemTask) -> dict:
    t0, s = time.time(), task["system"]
    try:
        res = IngestionAgent().run(s, task.get("source", "auto"), task.get("max_lines"))
        rate = res["stats"]["parse_rate"]
        res["status"] = "ok" if rate >= MIN_PARSE_RATE else "low_quality"
        msg = f"{res['lines']:,} lines, {res['templates']} templates, parse rate {rate:.1%}"
        out = {"ingested": {s: res}, "trace": [_step("ingestion", s, msg, t0)]}
        if res["status"] != "ok":
            out["errors"] = [{"agent": "ingestion", "system": s,
                              "error": f"parse rate {rate:.1%} below {MIN_PARSE_RATE:.0%}: check line_regex"}]
        return out
    except Exception as e:  # isolate: this system fails, the others continue
        return {"ingested": {s: {"status": "failed"}},
                "errors": [{"agent": "ingestion", "system": s, "error": repr(e), "trace": traceback.format_exc(limit=3)}],
                "trace": [_step("ingestion", s, f"FAILED: {e}", t0)]}


def severity_node(state: Day1State) -> dict:
    t0 = time.time()
    ok = [s for s, r in state["ingested"].items() if r.get("status") in ("ok", "low_quality")]
    try:
        res = SeverityAgent().run(ok)
        cv = res["metrics"]["unseen_template_cv"]
        msg = f"trained on {len(ok)} systems; unseen-template accuracy {cv['accuracy']}, macro-F1 {cv['macro_f1']}"
        return {"severity": {"status": "ok", **res}, "trace": [_step("severity", None, msg, t0)]}
    except Exception as e:
        return {"severity": {"status": "failed"},
                "errors": [{"agent": "severity", "system": None, "error": repr(e)}],
                "trace": [_step("severity", None, f"FAILED: {e} -> routing to rule-based fallback", t0)]}


def severity_fallback(state: Day1State) -> dict:
    """Graceful degradation: use the normalised native/rule level as the severity class."""
    t0 = time.time()
    for s, r in state["ingested"].items():
        if r.get("status") == "failed":
            continue
        df = pd.read_parquet(logs_path(s))
        df["sev_pred"] = df["severity"].astype(np.int8)
        df["sev_class"] = df["sev_pred"].map(dict(enumerate(SEV_CLASSES)))
        df["sev_conf"] = np.float32(1.0)
        df["sev_expected"] = (df["severity"] / 3).astype("float32")
        df.to_parquet(PROCESSED / s / "logs_scored.parquet", index=False)
    return {"severity": {"status": "fallback"}, "trace": [_step("severity", None, "rule-based fallback applied", t0)]}


def analyze_node(task: SystemTask) -> dict:
    t0, s = time.time(), task["system"]
    try:
        res = LogAnalysisAgent().run(s)
        res["status"] = "ok"
        msg = f"window {res['window']}: {res['flagged_windows']} flagged windows -> {res['incidents']} incidents"
        return {"analyses": {s: res}, "trace": [_step("log_analysis", s, msg, t0)]}
    except Exception as e:
        return {"analyses": {s: {"status": "failed"}},
                "errors": [{"agent": "log_analysis", "system": s, "error": repr(e), "trace": traceback.format_exc(limit=3)}],
                "trace": [_step("log_analysis", s, f"FAILED: {e}", t0)]}


def insight_node(state: Day1State) -> dict:
    t0 = time.time()
    ok = [s for s, r in state.get("analyses", {}).items() if r.get("status") == "ok"]
    if not ok:
        return {"insight": {"status": "skipped"}, "trace": [_step("insight", None, "no successful analyses", t0)]}
    res = InsightAgent().run(ok, use_llm=state.get("use_llm", False))
    return {"insight": {"status": "ok", **res}, "trace": [_step("insight", None, f"reports: {', '.join(res['reports'])}", t0)]}


# ---------------------------------------------------------------------------- routing
def fan_out_ingest(state: Day1State) -> list[Send]:
    return [Send("ingest", {"system": s, "source": state.get("source", "auto"),
                            "max_lines": state.get("max_lines")}) for s in state["systems"]]


def route_after_severity(state: Day1State):
    if state["severity"].get("status") != "ok":
        return "severity_fallback"
    return fan_out_analysis(state)


def fan_out_analysis(state: Day1State) -> list[Send]:
    return [Send("analyze", {"system": s}) for s, r in state["ingested"].items() if r.get("status") != "failed"]


def build_graph(checkpointer: Any | None = None):
    g = StateGraph(Day1State)
    g.add_node("plan", plan)
    g.add_node("ingest", ingest_node)
    g.add_node("severity", severity_node)
    g.add_node("severity_fallback", severity_fallback)
    g.add_node("analyze", analyze_node)
    g.add_node("insight", insight_node)

    g.add_edge(START, "plan")
    g.add_conditional_edges("plan", fan_out_ingest, ["ingest"])
    g.add_edge("ingest", "severity")                      # fan-in: waits for every branch
    g.add_conditional_edges("severity", route_after_severity, ["analyze", "severity_fallback"])
    g.add_conditional_edges("severity_fallback", fan_out_analysis, ["analyze"])
    g.add_edge("analyze", "insight")                      # fan-in
    g.add_edge("insight", END)
    return g.compile(checkpointer=checkpointer if checkpointer is not None else InMemorySaver())


def run_day1(systems: list[str] | None = None, source: str = "auto", max_lines: int | None = None,
             use_llm: bool = False, thread_id: str = "day1", on_update=None) -> dict:
    app = build_graph()
    cfg = {"configurable": {"thread_id": thread_id}}
    init: Day1State = {"systems": systems or [], "source": source, "max_lines": max_lines, "use_llm": use_llm}
    for update in app.stream(init, cfg, stream_mode="updates"):
        if on_update:
            on_update(update)
    return app.get_state(cfg).values


def run_sequential(systems: list[str] | None = None, source: str = "auto", max_lines: int | None = None,
                   use_llm: bool = False) -> dict:
    """Same agents, no LangGraph: proves the orchestrator holds no hidden logic and is
    not a single point of failure (python run_day1.py --no-graph)."""
    state: dict = {"systems": systems or [], "source": source, "max_lines": max_lines, "use_llm": use_llm,
                   "ingested": {}, "analyses": {}, "errors": [], "trace": []}

    def apply(delta: dict) -> None:
        for k, v in delta.items():
            if k in ("ingested", "analyses"):
                state[k] = merge(state[k], v)
            elif k in ("errors", "trace"):
                state[k] += v
            else:
                state[k] = v

    apply(plan(state))
    for s in state["systems"]:
        apply(ingest_node({"system": s, "source": source, "max_lines": max_lines}))
    apply(severity_node(state))
    if state["severity"].get("status") != "ok":
        apply(severity_fallback(state))
    for s, r in list(state["ingested"].items()):
        if r.get("status") != "failed":
            apply(analyze_node({"system": s}))
    apply(insight_node(state))
    return state


def mermaid() -> str:
    return build_graph().get_graph().draw_mermaid()
