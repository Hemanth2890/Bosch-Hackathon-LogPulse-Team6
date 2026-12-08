"""LogPulse Orchestrator (Agent 0): runs the agents in order, checks every hand-off, then publishes.

    python -m backend.orchestration.orchestrator                          both datasets, every step
    python -m backend.orchestration.orchestrator bgl
    python -m backend.orchestration.orchestrator bgl --from recommendation   reuse the earlier agents' outputs
    python -m backend.orchestration.orchestrator openstack --no-publish      agents only
    python -m backend.orchestration.orchestrator openstack --tests           also run unit tests for the web reports

Pipeline: one LangGraph graph per dataset. Without langgraph, a plain loop runs the same steps in the same order.

    log_analysis -> correlation -> prediction -> recommendation -> publish -> reports -> context

Correlation and prediction both need only Log Analysis. They run one after the other, not in parallel, so BGL
(about 3 GB per agent) does not need twice the memory.

For every step:
1. Dependencies. The steps it needs must have succeeded in THIS run, or been reused with --from. If not, the
   step is skipped, so no agent reads an older run's files after its upstream failed.
2. Run. The agent runs through its own `run(state)` LangGraph node. Log Analysis runs through its publish
   adapter, so publishing does not run it a second time.
3. Recovery. A transient error (file locked, timeout) is retried once after a short pause. Any other error
   stops the step and is escalated in the audit trail. The orchestrator never edits data to make a step pass.
4. Contract. Every declared output file must exist, have been written by this run, and pass
   `schema.validate`. Ids an agent cites from an upstream agent must exist there (the hand-off check).
5. Definition of done. The agent's own playbook checks are copied into the audit trail. A Fail is
   reported as a warning; it does not stop the pipeline.
6. Last good output. When Correlation, Prediction or Recommendation passes, its part of the LLM context is
   saved to data/processed/<ds>/last_good/<agent>.json. If it fails in a later run, the context uses that
   saved part, labelled with the run it came from, instead of leaving the agent out.

Writes:
- data/processed/<ds>/orchestrator_run.json: the audit trail, rewritten after every step, with the
  orchestrator's own definition of done.
- data/processed/orchestrator_runs.jsonl: one line per run.
- data/processed/<ds>/llm_context.json and llm_context.md: everything an LLM needs to reason about the run,
  in one file (backend/orchestration/llm_context.py). They are copied to data/published/<ds>/ when the run
  published. The final state the graph returns carries the same context under results["context"].

Rules and decisions: playbooks/orchestrator.md.
"""
from __future__ import annotations

import argparse
import importlib
import json
import sys
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Any, Callable, TypedDict

import pandas as pd

from backend.config import OUT, ROOT, schema
from backend.done import check as done_check, lines as done_lines, summary as done_summary

MAX_ATTEMPTS = 2            # first try + one retry, and only for transient errors
RETRY_PAUSE_S = 2.0
FRESH_SLACK_S = 2.0         # file-time resolution: an output older than the step's start minus this is stale
TRANSIENT = {"PermissionError", "TimeoutError", "BlockingIOError", "InterruptedError",
             "ConnectionError", "ConnectionResetError", "BrokenPipeError"}
OK = ("ok", "reused")
AUDIT_FILE = "orchestrator_run.json"
HISTORY = OUT / "orchestrator_runs.jsonl"


@dataclass(frozen=True)
class Step:
    id: str
    name: str
    needs: tuple[str, ...]
    outputs: tuple[tuple[str, str | None], ...] = ()     # (file in data/processed/<ds>/, schema table or None)
    report: str | None = None                             # the agent's report holding `definition_of_done`


STEPS: tuple[Step, ...] = (
    Step("log_analysis", "Log Analysis Agent", (),
         (("windows.parquet", "windows"), ("anomalies.parquet", "anomalies"), ("summary.json", None)), "summary.json"),
    Step("correlation", "Correlation / Root-cause Agent", ("log_analysis",),
         (("rca.parquet", "rca"), ("rca_report.json", None)), "rca_report.json"),
    Step("prediction", "Incident Prediction Agent", ("log_analysis",),
         (("prediction_report.json", None),), "prediction_report.json"),       # + predictions.parquet when trained
    # Recommendation reads rca.parquet and predictions.parquet when they exist, so it needs both to have
    # succeeded in this run; otherwise it would read the files an older run left behind.
    Step("recommendation", "Recommendation Agent", ("log_analysis", "correlation", "prediction"),
         (("recommendations.parquet", "recommendations"), ("recommendation_report.json", None)),
         "recommendation_report.json"),
    Step("publish", "Publish for the dashboard", ("log_analysis",)),
    Step("reports", "Web reports", ("publish",)),
    # Last, so it can describe the whole run. Needs only Log Analysis: with a later agent failed, the context
    # still says so, and uses that agent's last good findings, labelled as older, instead of this run's files.
    Step("context", "LLM context", ("log_analysis",)),
)
AGENT_STEPS = ("log_analysis", "correlation", "prediction", "recommendation")
LAST_GOOD_AGENTS = ("correlation", "prediction", "recommendation")   # = llm_context.FALLBACK_AGENTS
PUBLISH_STEPS = ("publish", "reports")


class AgentFailed(RuntimeError):
    """An agent's own run(state) node caught an exception and put it in state['errors']."""

    def __init__(self, message: str):
        super().__init__(message)
        # the nodes write "<agent>[<ds>]: <ExceptionType>: <message>"
        parts = message.split(": ", 2)
        self.kind = parts[1] if len(parts) > 1 else "AgentFailed"


def error_kind(e: BaseException) -> str:
    return e.kind if isinstance(e, AgentFailed) else type(e).__name__


def _merge(a: dict | None, b: dict | None) -> dict:
    return {**(a or {}), **(b or {})}


class RunState(TypedDict, total=False):
    dataset: str
    run_id: str
    steps: Annotated[dict, _merge]      # step id -> audit record
    results: Annotated[dict, _merge]    # step id -> what the agent's node returned (headline numbers, paths)


# ------------------------------------------------------------------ runners: one per step
def run_log_analysis(ds: str, mem: dict) -> dict:
    """Run Log Analysis through its publish adapter. That calls LogAnalysisAgent.analyze and also keeps the
    tables `integration.publish.write` needs, so publishing later does not run the agent a second time."""
    from integration.adapters import log_analysis_agent as adapter
    run = adapter.run(ds)
    mem["agent_run"] = run
    s = run.raw_summary
    return {"summary": str(OUT / ds / "summary.json"), "detection": s.get("detection"),
            "definition_of_done": (s.get("definition_of_done") or {}).get("summary")}


def agent_node(module: str, cls: str, key: str) -> Callable[[str, dict], dict]:
    """Run an agent through its own LangGraph node `run(state)`. The node catches exceptions and puts
    them in state['errors'], so an error there is raised again here for the retry logic."""
    def runner(ds: str, mem: dict) -> dict:
        agent = getattr(importlib.import_module(module), cls)()
        out = agent.run({"dataset": ds, "errors": []})
        if out.get("errors"):
            raise AgentFailed(out["errors"][-1])
        return out[key][ds]
    return runner


def run_publish(ds: str, mem: dict) -> dict:
    from integration.publish import PUBLISHED, write
    from integration.publish_agents import publish_agents
    out: dict[str, Any] = {}
    if "agent_run" in mem:
        out["log_analysis"] = write(mem["agent_run"], PUBLISHED / ds)["counts"]
    else:
        out["log_analysis"] = "reused: kept the Log Analysis files already published"
    out["agents"] = publish_agents(ds)
    return out


def run_reports(ds: str, mem: dict) -> dict:
    reports = importlib.import_module("integration.reports.__main__")
    reports.main([ds] + (["--tests"] if mem.get("tests") else []))
    index = json.loads((reports.PUBLISHED / "index.json").read_text(encoding="utf-8"))
    return {"agents": next((d["agents"] for d in index.get("datasets", []) if d["id"] == ds), {})}


def run_context(ds: str, mem: dict) -> dict:
    from backend.orchestration import llm_context
    # An agent that did not succeed in this run is described from its last good run, labelled, never from
    # the files this run left behind (llm_context.build).
    ctx = llm_context.build(ds, mem["audit"], mem["out_dir"])
    mem["context"] = ctx
    paths = write_context(ds, ctx, mem)
    return {"files": paths, "approx_tokens": ctx["size"]["approx_tokens"], "fallbacks": ctx["fallbacks"],
            "context": ctx}


def write_context(ds: str, ctx: dict, mem: dict) -> list[str]:
    from backend.orchestration.llm_context import to_markdown
    dirs = [mem["out_dir"] / ds]
    if (mem.get("published") or {}).get("publish") == "ok":
        dirs.append(mem["published_dir"] / ds)
    text, md = _clean_text(json.dumps(ctx, indent=1, default=str)), _clean_text(to_markdown(ctx))
    written = []
    for d in dirs:
        d.mkdir(parents=True, exist_ok=True)
        (d / "llm_context.json").write_text(text, encoding="utf-8")
        (d / "llm_context.md").write_text(md, encoding="utf-8")
        written.append(_clean_text(str(d / "llm_context.json")))
    return written


RUNNERS: dict[str, Callable[[str, dict], dict]] = {
    "log_analysis": run_log_analysis,
    "correlation": agent_node("backend.agents.correlation_agent", "CorrelationAgent", "correlation"),
    "prediction": agent_node("backend.agents.prediction_agent", "PredictionAgent", "prediction"),
    "recommendation": agent_node("backend.agents.recommendation_agent", "RecommendationAgent", "recommendation"),
    "publish": run_publish,
    "reports": run_reports,
    "context": run_context,
}


# ------------------------------------------------------------------ contract checks
def _json(p: Path) -> dict | None:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _as_list(v) -> list[str]:
    if v is None or (isinstance(v, float) and v != v):
        return []
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return [v] if v else []
    return [str(x) for x in (v if isinstance(v, (list, tuple)) else list(v))]


def handoff_problems(step_id: str, d: Path) -> list[str]:
    """Ids an agent cites from an upstream agent must exist in that agent's output."""
    def ids(name: str, col: str) -> set[str]:
        return set(pd.read_parquet(d / name, columns=[col])[col].astype(str))

    out = []
    if step_id == "correlation" and (d / "rca.parquet").exists() and (d / "anomalies.parquet").exists():
        rca = pd.read_parquet(d / "rca.parquet", columns=["anomaly_ids"])
        missing = {a for v in rca["anomaly_ids"] for a in _as_list(v)} - ids("anomalies.parquet", "anomaly_id")
        if missing:
            out.append(f"rca.parquet cites {len(missing)} anomaly_ids that are not in anomalies.parquet "
                       f"(e.g. {sorted(missing)[:3]})")
    if step_id == "recommendation" and (d / "recommendations.parquet").exists():
        rec = pd.read_parquet(d / "recommendations.parquet", columns=["source_kind", "source_id", "incident_id"])
        if (d / "anomalies.parquet").exists():
            missing = set(rec.loc[rec["source_kind"] == "anomaly", "source_id"].astype(str)) - ids("anomalies.parquet", "anomaly_id")
            if missing:
                out.append(f"recommendations.parquet answers {len(missing)} anomalies that are not in anomalies.parquet")
        if (d / "rca.parquet").exists():
            linked = {str(i) for i in rec["incident_id"].dropna() if str(i)}
            missing = linked - ids("rca.parquet", "rca_id")
            if missing:
                out.append(f"recommendations.parquet links {len(missing)} incident ids that are not in rca.parquet")
    return out


def verify(step: Step, ds: str, started: float | None, out_dir: Path | None = None) -> tuple[list[str], dict]:
    """Contract problems with a step's outputs, plus facts for the audit. started=None: reused, so no
    freshness check."""
    d = out_dir or OUT / ds
    problems: list[str] = []
    facts: dict[str, Any] = {}
    outputs = list(step.outputs)
    report = _json(d / step.report) if step.report else None
    if step.id == "prediction" and report:
        facts["prediction_status"] = report.get("status")
        if report.get("status") == "SUCCESS":
            outputs.append(("predictions.parquet", "predictions"))
        elif report.get("reason"):
            facts["prediction_reason"] = report["reason"]
    rows = {}
    for name, table in outputs:
        p = d / name
        if not p.exists():
            problems.append(f"{name} is missing")
            continue
        if started is not None and p.stat().st_mtime < started - FRESH_SLACK_S:
            problems.append(f"{name} was not rewritten by this run (stale file from an earlier run)")
        if table:
            df = pd.read_parquet(p)
            rows[name] = len(df)
            try:
                schema.validate(df, table)
            except ValueError as e:
                problems.append(f"{name}: {e}")
    if rows:
        facts["rows"] = rows
    if not problems:
        problems += handoff_problems(step.id, d)
    if report is not None:
        facts["definition_of_done"] = (report.get("definition_of_done") or {}).get("summary")
    return problems, facts


# ------------------------------------------------------------------ the orchestrator
def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _clean_text(text: str) -> str:
    """Never write a local user folder into the audit trail."""
    for local in sorted({str(ROOT), str(ROOT.resolve()), str(ROOT.parent)}, key=len, reverse=True):
        text = text.replace(json.dumps(local + "\\")[1:-1], "").replace(json.dumps(local)[1:-1], ".")
        text = text.replace(local + "\\", "").replace(local + "/", "").replace(local, ".")
    return text


class Orchestrator:
    name = "orchestrator"

    def __init__(self, publish: bool = True, tests: bool = False, start_from: str | None = None,
                 runners: dict[str, Callable[[str, dict], dict]] | None = None, out_dir: Path | None = None,
                 use_langgraph: bool = True, retry_pause_s: float = RETRY_PAUSE_S, published_dir: Path | None = None):
        ids = [s.id for s in STEPS]
        if start_from is not None and start_from not in ids:
            raise ValueError(f"unknown step '{start_from}'; steps: {', '.join(ids)}")
        self.steps = [s for s in STEPS if publish or s.id not in PUBLISH_STEPS]
        self.reuse = set(ids[:ids.index(start_from)]) if start_from else set()
        self.publish, self.tests, self.start_from = publish, tests, start_from
        self.runners = {**RUNNERS, **(runners or {})}
        self.out_dir = out_dir or OUT
        self.published_dir = published_dir or ROOT / "data" / "published"
        self.use_langgraph = use_langgraph
        self.retry_pause_s = retry_pause_s
        self.engine = "python"

    # ---------------------------------------------------------- one step
    def _node(self, step: Step, audit: dict, mem: dict) -> Callable[[RunState], dict]:
        def node(state: RunState) -> dict:
            ds, done = state["dataset"], state.get("steps") or {}
            rec: dict[str, Any] = {"id": step.id, "name": step.name, "needs": list(step.needs), "status": None,
                                   "attempts": 0, "errors": [], "problems": [], "warnings": [],
                                   "started_at": _now(), "finished_at": None, "seconds": 0.0}
            result: dict = {}
            blocked = [n for n in step.needs if (done.get(n) or {}).get("status") not in OK]
            t0 = time.time()
            if step.id in self.reuse:
                problems, facts = verify(step, ds, None, self.out_dir / ds)
                rec.update(facts)
                rec["status"] = "failed" if problems else "reused"
                rec["problems"] = problems
                rec["note"] = "reused the outputs of an earlier run (--from)"
            elif blocked:
                rec["status"] = "skipped"
                rec["note"] = f"not run: needs {', '.join(blocked)}, which did not succeed in this run"
            else:
                result, err = self._attempt(step, ds, mem, rec)
                if err is None:
                    problems, facts = verify(step, ds, t0, self.out_dir / ds) if step.outputs else ([], {})
                    rec.update(facts)
                    rec["problems"] = problems
                    rec["status"] = "failed" if problems else "ok"
                    if step.id == "context":
                        rec["approx_tokens"] = result.get("approx_tokens")
                        rec["files"] = result.get("files")
                        for agent, fb in (result.get("fallbacks") or {}).items():
                            rec.setdefault("fallbacks", {})[agent] = fb.get("from_run") if fb["used"] else None
                            rec["warnings"].append(
                                f"{agent} {fb['status_this_run']}: used its last good output from run {fb['from_run']}"
                                f" ({fb['anomaly_ids_still_present']} cited anomaly ids still present)" if fb["used"]
                                else f"{agent} {fb['status_this_run']}: no good run saved yet, findings left out")
                    if rec["status"] == "ok" and step.id in LAST_GOOD_AGENTS:
                        self._save_last_good(step.id, ds, audit["run_id"], rec)
                    if problems:
                        rec["note"] = "the agent finished but its outputs break the contract"
                else:
                    rec["status"] = "failed"
            dod = rec.get("definition_of_done") or {}
            if dod.get("Fail"):
                rec["warnings"].append(f"its own definition of done has {dod['Fail']} Fail(s); see its report")
            rec["seconds"] = round(time.time() - t0, 1)
            rec["finished_at"] = _now()
            audit["steps"].append(rec)
            if step.id in PUBLISH_STEPS:
                mem["published"][step.id] = rec["status"]
            self._write(audit)
            print(self._line(rec), flush=True)
            return {"steps": {step.id: rec}, "results": {step.id: result}}
        return node

    def _save_last_good(self, agent: str, ds: str, run_id: str, rec: dict) -> None:
        from backend.orchestration.llm_context import save_last_good
        try:
            save_last_good(ds, self.out_dir / ds, agent, run_id)
            rec["last_good_saved"] = True
        except Exception as e:      # the agent still passed; only a later fallback is lost
            rec["warnings"].append(f"could not save its last good output: {_clean_text(f'{type(e).__name__}: {e}')[:200]}")

    def _attempt(self, step: Step, ds: str, mem: dict, rec: dict) -> tuple[dict, str | None]:
        """Run with bounded retries. Returns (result, None) or ({}, error)."""
        err = None
        for attempt in range(1, MAX_ATTEMPTS + 1):
            rec["attempts"] = attempt
            try:
                result = self.runners[step.id](ds, mem) or {}
                if attempt > 1:
                    rec["recovery"] = f"recovered: succeeded on attempt {attempt} after a transient error"
                return result, None
            except Exception as e:  # every failure is recorded; none is hidden
                kind = error_kind(e)
                err = _clean_text(f"{kind}: {e}")[:600]
                rec["errors"].append({"attempt": attempt, "kind": kind, "error": err})
                if kind not in TRANSIENT:
                    rec["recovery"] = f"escalated: {kind} is not a transient error, so it was not retried"
                    break
                if attempt == MAX_ATTEMPTS:
                    rec["recovery"] = f"escalated: still failing after {MAX_ATTEMPTS} attempts"
                    break
                time.sleep(self.retry_pause_s)
        return {}, err

    # ---------------------------------------------------------- one dataset
    def run(self, dataset: str) -> dict:
        run_id = f"{dataset}-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{uuid.uuid4().hex[:6]}"
        audit = {"run_id": run_id, "dataset": dataset, "status": "running", "started_at": _now(),
                 "finished_at": None, "seconds": None, "engine": None, "from_step": self.start_from,
                 "publish": self.publish, "order": [s.id for s in self.steps], "steps": [],
                 "definition_of_done": None}
        mem: dict[str, Any] = {"tests": self.tests, "audit": audit, "out_dir": self.out_dir,
                               "published_dir": self.published_dir, "published": {}}
        nodes = [(s.id, self._node(s, audit, mem)) for s in self.steps]
        t0 = time.time()
        print(f"\n== orchestrator {run_id}: {' -> '.join(s.id for s in self.steps)}", flush=True)
        state: RunState = {"dataset": dataset, "run_id": run_id, "steps": {}, "results": {}}
        graph = self._graph(nodes) if self.use_langgraph else None
        audit["engine"] = self.engine
        if graph is not None:
            state = graph.invoke(state)
        else:
            for _, fn in nodes:
                upd = fn(state)
                state = {**state, "steps": _merge(state["steps"], upd["steps"]),
                         "results": _merge(state["results"], upd["results"])}
        audit["seconds"] = round(time.time() - t0, 1)
        audit["finished_at"] = _now()
        audit["status"] = overall_status(audit["steps"])
        checks = definition_of_done(audit, self.steps)
        audit["definition_of_done"] = {"summary": done_summary(checks), "checks": checks}
        self._write(audit)
        self._history(audit)
        if "context" in mem:          # the context was built mid-run: give it the run's final status and checks
            from backend.orchestration.llm_context import run_section
            mem["context"]["run"] = run_section(audit)
            mem["context"]["run"]["definition_of_done"] = audit["definition_of_done"]["summary"]
            write_context(dataset, mem["context"], mem)
        print(f"== {dataset}: {audit['status']} in {audit['seconds']} s; definition of done {audit['definition_of_done']['summary']}")
        print("\n".join(done_lines(checks)))
        results = dict(state.get("results", {}))
        if "context" in mem:
            results["context"] = {**results.get("context", {}), "context": mem["context"]}
        return {**audit, "results": results}

    def _graph(self, nodes):
        try:
            from langgraph.graph import END, START, StateGraph
        except ImportError:
            self.engine = "python (langgraph not installed)"
            return None
        g = StateGraph(RunState)
        for sid, fn in nodes:
            g.add_node(sid, fn)
        g.add_edge(START, nodes[0][0])
        for (a, _), (b, _) in zip(nodes, nodes[1:]):
            g.add_edge(a, b)
        g.add_edge(nodes[-1][0], END)
        self.engine = "langgraph"
        return g.compile()

    # ---------------------------------------------------------- audit trail
    def _write(self, audit: dict) -> None:
        d = self.out_dir / audit["dataset"]
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / (AUDIT_FILE + ".tmp")
        tmp.write_text(_clean_text(json.dumps(audit, indent=2, default=str)), encoding="utf-8")
        tmp.replace(d / AUDIT_FILE)

    def _history(self, audit: dict) -> None:
        line = {k: audit[k] for k in ("run_id", "dataset", "status", "started_at", "seconds", "engine", "from_step")}
        line["steps"] = {s["id"]: s["status"] for s in audit["steps"]}
        line["definition_of_done"] = audit["definition_of_done"]["summary"]
        with open(self.out_dir / HISTORY.name, "a", encoding="utf-8") as f:
            f.write(_clean_text(json.dumps(line, default=str)) + "\n")

    @staticmethod
    def _line(rec: dict) -> str:
        extra = rec.get("note") or ""
        if rec["errors"]:
            extra = rec["errors"][-1]["error"]
        if rec["problems"]:
            extra = "; ".join(rec["problems"])
        dod = rec.get("definition_of_done")
        return (f"  [{rec['status']:>7}] {rec['id']:<15} {rec['seconds']:>7.1f} s  attempts {rec['attempts']}"
                + (f"  DoD {dod}" if dod else "") + (f"  {extra}" if extra else ""))


def overall_status(steps: list[dict]) -> str:
    st = {s["id"]: s["status"] for s in steps}
    if st.get("log_analysis") not in OK:
        return "failed"
    return "ok" if all(v in OK for v in st.values()) else "partial"


def definition_of_done(audit: dict, steps: list[Step]) -> list[dict]:
    """The orchestrator's own checks (playbooks/orchestrator.md)."""
    recs = {s["id"]: s for s in audit["steps"]}
    ran = [s for s in audit["steps"] if s["status"] in ("ok", "failed") and s["attempts"]]
    checks = []

    order = [s.id for s in steps]
    seen = [s["id"] for s in audit["steps"]]
    late = [s["id"] for s in ran for n in s["needs"]
            if n in recs and recs[n]["finished_at"] and s["started_at"] < recs[n]["finished_at"]]
    checks.append(done_check("Agents ran in dependency order", seen == order and not late,
                             f"order {' -> '.join(seen)}" + (f"; started before an upstream finished: {late}" if late else "")))

    bad = [s["id"] for s in audit["steps"] if s["attempts"] and any((recs.get(n) or {}).get("status") not in OK for n in s["needs"])]
    skipped = [s["id"] for s in audit["steps"] if s["status"] == "skipped"]
    checks.append(done_check("No agent ran after its upstream failed", not bad,
                             f"skipped: {', '.join(skipped) or 'none'}" + (f"; ran anyway: {bad}" if bad else "")))

    # Agents whose outputs were checked: not skipped, and not stopped by an error before writing anything.
    agents = [s for s in audit["steps"] if s["id"] in AGENT_STEPS and s["status"] != "skipped"
              and not (s["status"] == "failed" and s["errors"] and not s["problems"])]
    broken = {s["id"]: s["problems"] for s in agents if s["problems"]}
    checks.append(done_check("Every agent's outputs are fresh and pass schema.validate",
                             None if not agents else not broken,
                             "; ".join(f"{k}: {'; '.join(v)}" for k, v in broken.items())
                             or f"{len(agents)} agent(s) checked: " + ", ".join(
                                 f"{s['id']} {sum((s.get('rows') or {}).values()):,} rows" for s in agents)))

    hand = [s for s in agents if s["id"] in ("correlation", "recommendation")]
    hand_bad = [p for s in hand for p in s["problems"] if "cites" in p or "answers" in p or "links" in p]
    checks.append(done_check("Hand-offs: ids cited from an upstream agent exist there",
                             None if not hand else not hand_bad,
                             "; ".join(hand_bad) or (f"checked {', '.join(s['id'] for s in hand)}" if hand else
                                                     "correlation and recommendation did not run")))

    wrong_retry = [s["id"] for s in audit["steps"]
                   if s["attempts"] > MAX_ATTEMPTS or (s["attempts"] > 1 and any(e["kind"] not in TRANSIENT for e in s["errors"][:-1]))]
    retries = sum(max(0, s["attempts"] - 1) for s in audit["steps"])
    checks.append(done_check(f"Retried only transient errors, at most {MAX_ATTEMPTS} attempts", not wrong_retry,
                             f"{retries} retr{'y' if retries == 1 else 'ies'}" + (f"; wrong: {wrong_retry}" if wrong_retry else "")))

    errors = [s["id"] for s in audit["steps"] if s["status"] == "failed"]
    checks.append(done_check("Every failure is recorded with its error and recovery decision",
                             all(s["errors"] or s["problems"] for s in audit["steps"] if s["status"] == "failed"),
                             f"failed: {', '.join(errors) or 'none'}"))

    ok_agents = [s for s in agents if s["status"] == "ok"]
    no_dod = [s["id"] for s in ok_agents if not s.get("definition_of_done")]
    fails = {s["id"]: s["definition_of_done"]["Fail"] for s in ok_agents if (s.get("definition_of_done") or {}).get("Fail")}
    checks.append(done_check("Every agent wrote its definition-of-done checks", None if not ok_agents else not no_dod,
                             (f"missing: {no_dod}; " if no_dod else "")
                             + ("Fails reported (not hidden): " + ", ".join(f"{k} {v}" for k, v in fails.items())
                                if fails else "no Fails")))

    c = recs.get("context")
    fb = (c or {}).get("fallbacks") or {}
    checks.append(done_check("Wrote the LLM context (llm_context.json / .md)", None if not c else c["status"] == "ok",
                             "not in this run" if not c else
                             f"{c['status']}" + (f", about {c.get('approx_tokens'):,} tokens" if c.get("approx_tokens") else "")
                             + "".join(f"; {a} from last good run {r}" if r else f"; {a} left out (no good run saved)"
                                       for a, r in fb.items())))

    if audit.get("publish"):
        pub = [recs.get(s) for s in PUBLISH_STEPS]
        checks.append(done_check("Published for the dashboard and the web UI",
                                 all(p and p["status"] == "ok" for p in pub),
                                 ", ".join(f"{s} {(recs.get(s) or {}).get('status')}" for s in PUBLISH_STEPS)))
    else:
        checks.append(done_check("Published for the dashboard and the web UI", None, "--no-publish: not published"))
    return checks


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("datasets", nargs="*", default=["openstack", "bgl"])
    ap.add_argument("--from", dest="start_from", choices=[s.id for s in STEPS],
                    help="start at this step and reuse the outputs of the steps before it")
    ap.add_argument("--no-publish", action="store_true", help="run the agents only")
    ap.add_argument("--tests", action="store_true", help="run each agent's unit tests for the web reports")
    ap.add_argument("--no-langgraph", action="store_true", help="run the steps in a plain loop")
    args = ap.parse_args(argv)
    orch = Orchestrator(publish=not args.no_publish, tests=args.tests, start_from=args.start_from,
                        use_langgraph=not args.no_langgraph)
    statuses = {ds: orch.run(ds)["status"] for ds in args.datasets}
    print("\n" + ", ".join(f"{d}: {s}" for d, s in statuses.items()))
    return 0 if all(s == "ok" for s in statuses.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
