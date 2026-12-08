"""One self-contained context file per dataset for an LLM, such as the Advisor agent or any chat model.

The orchestrator calls `build()` as its last step and writes:
    data/processed/<ds>/llm_context.json   the context, as data
    data/processed/<ds>/llm_context.md     the same, as a prompt-ready document
and copies both to data/published/<ds>/ when the run published.

An LLM given this file can answer from it without opening any other file. It contains:
- what the data is;
- how this run went;
- what every agent does, its results against baselines, its failed or unverified checks and its caveats;
- the top findings of each agent, with the real log lines they cite;
- how the ids link up.

If Correlation, Prediction or Recommendation did not succeed in this run, its findings come from its last good
run instead, saved by `save_last_good()` after every run it passed. They are labelled with that run's id and time,
and with how many of the anomaly ids they cite still exist in this run's anomalies, so an LLM can say they are
older. With no good run saved yet, that agent's findings are left out. `fallbacks` in the context lists both cases.

Label columns (`f_*`) are left out of the findings, as on the dashboard. Whether an alert was a real failure is
only in the agents' held-out test results. Every list is capped (TOP rows, LINES_PER_FINDING log lines each),
so the file stays at a size a model can take whole; `size.approx_tokens` says how big it is.
"""
from __future__ import annotations

import importlib
import json
from pathlib import Path
from typing import Any

import pandas as pd

TOP = 12                    # rows per findings list
LINES_PER_FINDING = 3       # evidence log lines quoted per finding
MSG_CHARS = 240

ID_GUIDE = {
    "event_id": "One log line: '<dataset>:<file>:<line_no>' (e.g. bgl:BGL:4962 is line 4962 of BGL.log). "
                "Its text is in evidence_lines.",
    "anomaly_id": "Log Analysis finding, e.g. BGL-A00314: an abnormal time window or a slow VM, with severity and evidence event_ids.",
    "rca_id": "Correlation incident, e.g. BGL-C0001: related anomalies grouped together, with ranked root-cause candidates. "
              "Lists its anomaly_ids.",
    "prediction": "Risk that an incident starts within horizon_s after as_of, for one component (scope:scope_value). "
                  "Levels Low / Medium / High.",
    "rec_id": "Recommended action, e.g. BGL-A00314-R1 = rank 1 action for anomaly BGL-A00314. Its incident_id links to "
              "the rca_id, and source_id to the anomaly (or prediction episode) that triggered it.",
    "ground truth": "Labelled failures (incident ids like BGL-GT-0001) are used only to score the agents, never by them.",
}
OK = ("ok", "reused")
FALLBACK_AGENTS = ("correlation", "prediction", "recommendation")
FINDING_KEYS = {
    "log_analysis": ("anomalies_total", "anomalies_by_severity", "top_anomalies"),
    "correlation": ("incidents_total", "incidents_by_confidence", "top_incidents"),
    "prediction": ("predictions_by_level", "top_risks"),
    "recommendation": ("actions_total", "actions_by_priority", "top_actions"),
}
LAST_GOOD_DIR = "last_good"
INSTRUCTIONS = ("You are given the outputs of LogPulse, a multi-agent log analysis pipeline. Answer only from this "
                "context. Cite the ids (anomaly_id, rca_id, rec_id, event_id) behind every claim. Say plainly when the "
                "context does not contain the answer. Treat root causes as candidates and predictions as risks, not facts. "
                "An agent's 'tests' compare its held-out results with a baseline: 'pass' means it clearly beats the baseline, "
                "'weak' means only slightly, and 'fail', 'info' or 'missing' mean it is not proven. "
                "If 'fallbacks' says an agent's findings come from an earlier run, say so whenever you use them: that "
                "agent failed in this run, and its findings may not match this run's anomalies.")


def _list(v) -> list:
    if v is None or (isinstance(v, float) and v != v):
        return []
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return [v]
    return list(v) if isinstance(v, (list, tuple)) else [v]


def _jload(v, default=None):
    if isinstance(v, str):
        try:
            return json.loads(v)
        except ValueError:
            return default
    return v if v is not None else default


def _iso(v) -> str | None:
    if v is None or (isinstance(v, float) and v != v):
        return None
    try:
        return pd.Timestamp(v).isoformat()
    except (ValueError, TypeError):
        return str(v)


def _num(v, nd=3):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else round(f, nd)


def _read(d: Path, name: str, columns=None) -> pd.DataFrame | None:
    p = d / name
    if not p.exists():
        return None
    try:
        df = pd.read_parquet(p, columns=columns)
    except Exception:                                                     # a column the agent no longer writes
        df = pd.read_parquet(p)
    return df[[c for c in df.columns if not c.startswith("f_")]]          # no label columns


def _json(d: Path, name: str) -> dict:
    try:
        return json.loads((d / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


# ------------------------------------------------------------------ sections
def dataset_section(ds: str, d: Path) -> dict:
    from integration.reports.registry import DATASETS
    s = _json(d, "summary.json")
    o = s.get("overview", {})
    det = s.get("detection", {})
    return {"id": ds, **DATASETS.get(ds, {"name": ds}), "events": o.get("events"), "start": o.get("start"),
            "end": o.get("end"), "window": s.get("window"), "levels": o.get("levels"), "services": o.get("services"),
            "message_templates": o.get("templates"), "labelled_failures": det.get("ground_truth_incidents")}


def run_section(audit: dict) -> dict:
    return {"run_id": audit.get("run_id"), "status": audit.get("status"), "started_at": audit.get("started_at"),
            "engine": audit.get("engine"), "from_step": audit.get("from_step"),
            "steps": [{k: s.get(k) for k in ("id", "status", "seconds", "attempts", "recovery", "note")
                       if s.get(k) not in (None, "", [])}
                      | ({"problems": s["problems"]} if s.get("problems") else {})
                      | ({"warnings": s["warnings"]} if s.get("warnings") else {})
                      for s in audit.get("steps", [])]}


def agent_entry(ds: str, d: Path, a: dict) -> dict:
    """One agent as the web UI sees it (its report adapter), cut down to what a model needs."""
    from integration.reports.common import Ctx
    entry: dict[str, Any] = {"name": a["name"], "role": a["role"]}
    if a["adapter"] is None:
        return entry
    mod = importlib.import_module(a["adapter"])
    ctx = Ctx(ds, d)
    if not ctx.has(*getattr(mod, "OUTPUTS", ())):
        entry["report"] = "no outputs"
        return entry
    try:
        body = mod.build(ctx)
    except Exception as e:   # one broken adapter must not lose the rest of the context
        entry["report"] = f"unavailable: {type(e).__name__}: {e}"
        return entry
    entry["headline"] = {k["label"]: int(k["value"]) if isinstance(k["value"], float) and k["value"].is_integer()
                         else k["value"] for k in body.get("kpis", []) if k.get("value") is not None}
    entry["tests"] = [{"name": t["name"], "question": t["question"], "value": _num(t["value"], 4),
                       "baseline": _num(t["baseline"], 4), "baseline_name": t.get("baseline_name"),
                       "verdict": t["verdict"], **({"n": t["n"]} if t.get("n") is not None else {}),
                       **({"note": t["note"]} if t.get("note") else {})} for t in body.get("tests", [])]
    entry["checks_not_passed"] = [f"{c['name']}: {c['detail']}" for c in body.get("checks", []) if c["status"] != "pass"]
    rep = _json(d, a["playbook"][1]) if a.get("playbook") else {}
    dod = rep.get("definition_of_done") or {}
    if dod:
        entry["definition_of_done"] = {"summary": dod.get("summary"),
                                       "not_passed": [f"[{c['status']}] {c['check']}: {c['evidence']}"
                                                      for c in dod.get("checks", []) if c.get("status") != "Pass"]}
    if body.get("notes"):
        entry["caveats"] = body["notes"]
    return entry


def agents_section(ds: str, d: Path, audit: dict) -> dict:
    from integration.reports.registry import AGENTS
    status = {s["id"]: s["status"] for s in audit.get("steps", [])}
    out = {}
    for a in AGENTS:
        if a["id"] == "orchestrator":
            continue
        status_this_run = "planned (not built yet)" if a["adapter"] is None else status.get(a["id"], "not in pipeline")
        out[a["id"]] = {**agent_entry(ds, d, a), "status_this_run": status_this_run}
    return out


def findings_section(d: Path, agents=tuple(FINDING_KEYS)) -> tuple[dict, set[str]]:
    """Top findings of the given agents, read from their files in d, and the event ids they cite."""
    cited: set[str] = set()

    def ev(v) -> list[str]:
        ids = [str(x) for x in _list(v)][:LINES_PER_FINDING]
        cited.update(ids)
        return ids

    sev = {"High": 0, "Medium": 1, "Low": 2}
    out: dict[str, Any] = {}

    a = _read(d, "anomalies.parquet") if "log_analysis" in agents else None
    if a is not None and len(a):
        out["anomalies_total"] = int(len(a))
        out["anomalies_by_severity"] = a["severity"].value_counts().to_dict()
        score = next((c for c in ("score", "score_raw", "points") if c in a.columns), None)   # schema: score
        top = a.assign(_s=a["severity"].map(sev)).sort_values(["_s"] + ([score] if score else []),
                                                              ascending=[True] + ([False] if score else [])).head(TOP)
        out["top_anomalies"] = []
        for r in top.to_dict(orient="records"):            # optional columns (kind, reasons, services) may be absent
            x = {"anomaly_id": r["anomaly_id"], "severity": r["severity"], "start": _iso(r["start"]), "end": _iso(r["end"]),
                 "where": f"{r['scope']}:{r['scope_value']}", "signal": r["signal"], "detector": r["detector"],
                 "explanation": r["explanation"]}
            if r.get("kind"):
                x["kind"] = r["kind"]
            if r.get("reasons") is not None:
                x["reasons"] = _list(r["reasons"])[:4]
            if r.get("services") is not None:
                x["services"] = _jload(r["services"], {})
            x["evidence"] = ev(r["evidence_event_ids"])
            out["top_anomalies"].append(x)

    rca = _read(d, "rca.parquet") if "correlation" in agents else None
    if rca is not None and len(rca):
        out["incidents_total"] = int(len(rca))
        out["incidents_by_confidence"] = rca["confidence"].value_counts().to_dict()
        c = {"High": 0, "Medium": 1, "Low": 2}
        top = rca.assign(_c=rca["confidence"].map(c), _s=rca["severity"].map(sev)) \
                 .sort_values(["_c", "_s", "top_score"], ascending=[True, True, False]).head(TOP)
        out["top_incidents"] = [{
            "rca_id": r.rca_id, "severity": r.severity, "confidence": r.confidence, "start": _iso(r.start),
            "end": _iso(r.end), "anomaly_ids": _list(r.anomaly_ids)[:10], "top_cause": r.top_cause,
            "top_cause_location": r.top_cause_location, "top_score": _num(r.top_score),
            "candidates": [{"component": x.get("component"), "score": x.get("score"), "why": x.get("explanation")}
                           for x in (_jload(r.root_causes, []) or [])[:3]],
            "suspected_dependencies": _list(r.suspected_dependencies), "explanation": r.explanation,
            "evidence": ev(r.evidence_event_ids)} for r in top.itertuples()]

    p = None if "prediction" not in agents else _read(d, "predictions.parquet", ["scope", "scope_value", "as_of", "horizon_s", "risk_score", "risk_level",
                                         "time_to_failure_s", "top_factors", "evidence_event_ids"])
    if p is not None and len(p):
        out["predictions_by_level"] = p["risk_level"].value_counts().to_dict()
        hi = p[p["risk_level"] == "High"].sort_values("risk_score", ascending=False)
        hi = hi.drop_duplicates(["scope", "scope_value"]).head(TOP)
        out["top_risks"] = [{
            "component": f"{r.scope}:{r.scope_value}", "as_of": _iso(r.as_of), "horizon_min": _num(r.horizon_s / 60, 1),
            "risk_level": r.risk_level, "risk_score": _num(r.risk_score),
            "time_to_failure_s": _num(r.time_to_failure_s, 0),
            "top_factors": [f"{f.get('feature')} (contribution {f.get('contribution')})" for f in (_jload(r.top_factors, []) or [])[:3]],
            "evidence": ev(r.evidence_event_ids)} for r in hi.itertuples()]

    rec = _read(d, "recommendations.parquet") if "recommendation" in agents else None
    if rec is not None and len(rec):
        out["actions_total"] = int(len(rec))
        out["actions_by_priority"] = rec["priority"].value_counts().to_dict()
        top = rec.assign(_p=rec["priority"].map(sev)).sort_values(["_p", "priority_score"], ascending=[True, False])
        top = top.drop_duplicates(["category", "action"]).head(TOP)
        out["top_actions"] = [{
            "rec_id": r.rec_id, "priority": r.priority, "action": r.action, "action_type": r.action_type,
            "category": r.category, "target": r.target, "confidence": _num(r.confidence),
            "needs_approval": bool(r.approval_required), "expected_recovery_s": _num(r.expected_recovery_s, 0),
            "triggered_by": f"{r.source_kind} {r.source_id}", "incident_id": r.incident_id,
            "why": r.reason, "wrong_if": r.invalidated_if, "evidence": ev(r.evidence_event_ids)} for r in top.itertuples()]
    return out, cited


def evidence_lines(ds: str, ids: set[str]) -> dict[str, str]:
    if not ids:
        return {}
    try:
        from integration.reports.__main__ import events_lookup
        rows = events_lookup(ds, ids)
    except Exception:
        return {}
    out = {}
    for i in sorted(ids):
        r = rows.get(i)
        if r:
            where = r.get("host") or r.get("component") or r.get("service") or ""
            msg = str(r.get("message") or r.get("raw") or "")[:MSG_CHARS]
            out[i] = f"{r.get('ts', '')} {r.get('level', '')} {r.get('service', '')} {where}: {msg}".strip()
    return out


# ------------------------------------------------------------------ last good output of each agent
def _cited_anomalies(agent: str, findings: dict) -> list[str]:
    if agent == "correlation":
        return sorted({str(a) for x in findings.get("top_incidents", []) for a in x["anomaly_ids"]})
    if agent == "recommendation":
        return sorted({x["triggered_by"].split(" ", 1)[1] for x in findings.get("top_actions", [])
                       if x["triggered_by"].startswith("anomaly ")})
    return []


def save_last_good(ds: str, d: Path, agent: str, run_id: str) -> Path:
    """After `agent` passed every check in run `run_id`, keep the part of the context it gives (report summary,
    top findings, cited ids), so a later run where it fails can still describe it, labelled as older."""
    from integration.reports.registry import AGENTS
    a = next(x for x in AGENTS if x["id"] == agent)
    findings, cited = findings_section(d, (agent,))
    part = {"contract": "last-good/1", "agent": agent, "run_id": run_id,
            "saved_at": pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds"),
            "entry": {k: v for k, v in agent_entry(ds, d, a).items() if k not in ("name", "role")},
            "findings": findings, "cited_events": sorted(cited), "cited_anomalies": _cited_anomalies(agent, findings)}
    out = d / LAST_GOOD_DIR
    out.mkdir(parents=True, exist_ok=True)
    tmp = out / f"{agent}.json.tmp"
    tmp.write_text(json.dumps(part, indent=1, default=str), encoding="utf-8")
    tmp.replace(out / f"{agent}.json")
    return out / f"{agent}.json"


def load_last_good(d: Path, agent: str) -> dict | None:
    part = _json(d / LAST_GOOD_DIR, f"{agent}.json")
    return part if part.get("contract") == "last-good/1" and part.get("agent") == agent else None


def build(ds: str, audit: dict, out_dir: Path) -> dict:
    d = out_dir / ds
    findings, cited = findings_section(d)
    agents = agents_section(ds, d, audit)
    status = {s["id"]: s["status"] for s in audit.get("steps", [])}
    anomaly_ids = None
    fallbacks = {}
    for agent in FALLBACK_AGENTS:
        if agent not in status or status[agent] in OK:
            continue
        # This run's files for the agent are missing, half-written or from an older run: never describe them.
        for k in FINDING_KEYS[agent]:
            findings.pop(k, None)
        entry = {k: agents[agent][k] for k in ("name", "role", "status_this_run")}
        part = load_last_good(d, agent)
        if part is None:
            fallbacks[agent] = {"status_this_run": status[agent], "used": False,
                                "note": "no good run saved yet, so its findings are left out"}
        else:
            if anomaly_ids is None:
                a = _read(d, "anomalies.parquet", ["anomaly_id"])
                anomaly_ids = set() if a is None else set(a["anomaly_id"].astype(str))
            refs = part.get("cited_anomalies", [])
            still = sum(r in anomaly_ids for r in refs)
            fallbacks[agent] = {"status_this_run": status[agent], "used": True, "from_run": part["run_id"],
                                "saved_at": part["saved_at"],
                                "anomaly_ids_still_present": f"{still} of {len(refs)}" if refs else "n/a",
                                "note": f"findings below are from run {part['run_id']} ({part['saved_at']}), the last "
                                        f"run this agent passed; it {status[agent]} in this run"}
            entry.update(part["entry"])
            findings.update({k: v for k, v in part["findings"].items() if k in FINDING_KEYS[agent]})
            cited.update(part.get("cited_events", []))
        entry["fallback"] = fallbacks[agent]
        agents[agent] = entry
    lines = evidence_lines(ds, cited)
    ctx = {"contract": "llm-context/1", "instructions": INSTRUCTIONS, "dataset": dataset_section(ds, d),
           "run": run_section(audit), "pipeline": "log_analysis -> correlation (root causes) and prediction (risk) "
           "-> recommendation (actions); the advisor agent is planned", "id_guide": ID_GUIDE,
           "fallbacks": fallbacks, "agents": agents, "findings": findings, "evidence_lines": lines,
           "evidence_lines_missing": sorted(cited - lines.keys())[:20]}
    text = json.dumps(ctx, default=str)
    ctx["size"] = {"chars": len(text), "approx_tokens": len(text) // 4}
    return ctx


# ------------------------------------------------------------------ markdown, for pasting into a prompt
def to_markdown(ctx: dict) -> str:
    d, r = ctx["dataset"], ctx["run"]
    md = [f"# LogPulse context: {d.get('name', d['id'])}", "", ctx["instructions"], "",
          "## Dataset",
          f"{d.get('domain', '')}. {d.get('events')} log lines from {d.get('start')} to {d.get('end')}, "
          f"in {d.get('window')} windows. Labels: {d.get('labels', 'n/a')}",
          f"Levels: {d.get('levels')}. Services: {d.get('services')}.", "",
          f"## This run ({r['run_id']}: {r['status']})"]
    md += [f"- {s['id']}: {s['status']}" + (f" ({'; '.join(s.get('problems', []) + s.get('warnings', []))})"
                                            if s.get("problems") or s.get("warnings") else "") for s in r["steps"]]
    for agent, fb in (ctx.get("fallbacks") or {}).items():
        md.append(f"- **{agent} fallback**: " + (f"{fb['note']}; anomaly ids they cite that still exist in this run: "
                                                  f"{fb['anomaly_ids_still_present']}" if fb["used"] else fb["note"]))
    md += ["", "## How ids link", *[f"- **{k}**: {v}" for k, v in ctx["id_guide"].items()], "", "## Agents"]
    for aid, a in ctx["agents"].items():
        md += [f"### {a['name']} ({a['status_this_run']})", a["role"]]
        if (a.get("fallback") or {}).get("used"):
            md.append(f"Report from its last good run {a['fallback']['from_run']} ({a['fallback']['saved_at']}).")
        if a.get("headline"):
            md.append("Headline: " + "; ".join(f"{k} {v}" for k, v in a["headline"].items()))
        for t in a.get("tests", []):
            base = f" vs {t['baseline']} ({t['baseline_name']})" if t.get("baseline") is not None else ""
            md.append(f"- test **{t['verdict']}**: {t['name']}: {t['value']}{base}" + (f". {t['note']}" if t.get("note") else ""))
        md += [f"- check: {c}" for c in a.get("checks_not_passed", [])]
        md += [f"- definition of done {x}" for x in (a.get("definition_of_done") or {}).get("not_passed", [])]
        md += [f"- caveat: {c}" for c in a.get("caveats", [])]
        md.append("")
    f = ctx["findings"]

    def older(agent: str) -> str:
        fb = (ctx.get("fallbacks") or {}).get(agent) or {}
        return f" (FROM AN EARLIER RUN: {fb['from_run']}, {fb['saved_at']})" if fb.get("used") else ""

    if f.get("top_anomalies"):
        md += [f"## Top anomalies ({f['anomalies_total']} total, {f['anomalies_by_severity']})"]
        md += [f"- {x['anomaly_id']} [{x['severity']}] {x['start']} {x['where']}: {x['explanation']}. Evidence {x['evidence']}"
               for x in f["top_anomalies"]]
        md.append("")
    if f.get("top_incidents"):
        md += [f"## Top incidents and root-cause candidates ({f['incidents_total']} total){older('correlation')}"]
        md += [f"- {x['rca_id']} [{x['severity']}, {x['confidence']} confidence] {x['start']}: {x['explanation']} "
               f"Anomalies {x['anomaly_ids']}. Evidence {x['evidence']}" for x in f["top_incidents"]]
        md.append("")
    if f.get("top_risks"):
        md += [f"## Highest predicted risks ({f['predictions_by_level']}){older('prediction')}"]
        md += [f"- {x['component']} at {x['as_of']}: {x['risk_level']} ({x['risk_score']}) within {x['horizon_min']} min; "
               f"factors {x['top_factors']}" for x in f["top_risks"]]
        md.append("")
    if f.get("top_actions"):
        md += [f"## Top recommended actions ({f['actions_total']} total, {f['actions_by_priority']}){older('recommendation')}"]
        md += [f"- {x['rec_id']} [{x['priority']}, confidence {x['confidence']}{', needs approval' if x['needs_approval'] else ''}] "
               f"{x['action']} Target {x['target']}. Why: {x['why']} Wrong if: {x['wrong_if']}" for x in f["top_actions"]]
        md.append("")
    if ctx["evidence_lines"]:
        md += ["## Evidence log lines", *[f"- `{k}` {v}" for k, v in ctx["evidence_lines"].items()], ""]
    return "\n".join(md)
