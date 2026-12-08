"""Advisor Agent (Agent 5): plain-language questions in, evidence-backed answers out.

The LLM decides nothing. It does two language jobs only:
  1. parse:  question -> Plan (dataset, what kind of question, which id / time / component). JSON only.
  2. word:   evidence bundle -> a short answer that restates the bundle, citing its ids.
In between, the ORCHESTRATOR collects the evidence: backend/orchestration/evidence.py looks up what every agent
found for that incident, links it by id, quotes the log lines and builds the explanation heatmaps. The reason
chain is the agents' findings, in order; the LLM may not add causes, numbers or ids that are not in it.

Without a key (or when Gemini is busy) both jobs fall back to rules: a regex parser and a template answer
from the same bundle, so the demo never depends on the API being up.

    python -m backend.advisor.agent bgl "Why did the compute card crash on 5 December?"
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

import yaml

from backend.orchestration.evidence import Plan, Source, gather

ROOT = Path(__file__).resolve().parents[2]
ID_RX = re.compile(r"\b(?:BGL|OPENSTACK)-[A-Z0-9][A-Z0-9-]*\d\b", re.I)
EVENT_RX = re.compile(r"\b(?:bgl|openstack):[A-Za-z0-9_.\-]+:\d+\b")

PARSE_PROMPT = """You turn a question about LogPulse (a log analysis system) into a JSON query. You do not answer it.
Fields:
- dataset: "bgl" (BlueGene/L supercomputer, 2005-2006) or "openstack" (cloud, May 2017). Default: the current dataset.
- intent: "explain" (why did something happen / what caused / explain an incident, anomaly, failure, crash, error),
  "summary" (what happened in a period, overall status, list incidents), "quality" (how good / reliable / accurate an
  agent or result is; test results, verdicts, weak or failed results, baselines; how many things an agent found), "define" (what a term, metric, chart or method means).
- item_id: an id written in the question, e.g. BGL-C1197, BGL-A00233, BGL-A00146-R1, BGL-GT-0397. Else null.
- time_from, time_to: ISO dates or date-times mentioned (YYYY-MM-DD or YYYY-MM-DD HH:MM). Else null.
- component: a service, rack, midplane, host or VM written literally in the question (KERNEL, R63, nova-compute ...).
  Never infer one from a description. Else null.
- agent: for quality: log_analysis, correlation, prediction or recommendation. Else null.
- term: for define: the term asked about. Else null.
"""
PLAN_SCHEMA = {"type": "object", "properties": {
    "dataset": {"type": "string", "enum": ["bgl", "openstack"]},
    "intent": {"type": "string", "enum": ["explain", "summary", "quality", "define"]},
    "item_id": {"type": ["string", "null"]}, "time_from": {"type": ["string", "null"]},
    "time_to": {"type": ["string", "null"]}, "component": {"type": ["string", "null"]},
    "agent": {"type": ["string", "null"], "enum": ["log_analysis", "correlation", "prediction", "recommendation", None]},
    "term": {"type": ["string", "null"]}}, "required": ["dataset", "intent"]}

WORD_PROMPT = """You are the LogPulse Advisor. Write the answer to the user's question using ONLY the evidence JSON
given, which the orchestrator collected from the agents. Rules:
- Do not add any cause, number, time, id or log line that is not in the evidence. Do not speculate.
- Start with a one- or two-sentence direct answer in plain language, then 3-6 short bullets following the
  reason_chain order. Cite the ids in the evidence (e.g. BGL-C1197, BGL-A00033, event ids) where they apply.
- Say how far to trust it using `proof` (held-out result vs baseline), briefly.
- If the evidence says nothing matched, say so and suggest what to ask instead.
- Root causes are the agents' most likely candidates, not certainties; say "most likely".
- Markdown, under 180 words. No headings. Plain numbers: no LaTeX, no $ signs."""


def settings() -> dict:
    p = ROOT / "configs" / "advisor.yaml"
    s = yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else {}
    _load_env()
    if os.environ.get("GEMINI_MODEL"):
        s["model"] = os.environ["GEMINI_MODEL"]
    return s


def _load_env() -> None:
    p = ROOT / ".env"
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            if v.strip():
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


class AdvisorError(RuntimeError):
    pass


class Gemini:
    def __init__(self, s: dict):
        key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not key:
            raise AdvisorError("no GEMINI_API_KEY")
        from google import genai
        from google.genai import types
        self.t = types
        self.client = genai.Client(api_key=key, http_options=types.HttpOptions(timeout=int(1000 * s.get("timeout_s", 25))))
        self.models = [s.get("model", "gemini-2.5-flash")] + ([s["fallback_model"]] if s.get("fallback_model") else [])
        self.temperature = s.get("temperature", 0.2)
        self.used = None

    def _gen(self, contents: str, config) -> str:
        from google.genai import errors
        last = None
        for m in self.models:
            try:
                r = self.client.models.generate_content(model=m, contents=contents, config=config)
                self.used = m
                return r.text or ""
            except errors.APIError as e:
                last = e
                if getattr(e, "code", None) in (429, 500, 503, 504, 404):
                    continue
                raise AdvisorError(f"Gemini error {getattr(e, 'code', '')}: {str(e)[:200]}") from e
            except Exception as e:  # noqa: BLE001  timeouts and network errors: try the next model
                last = e
                continue
        raise AdvisorError(f"Gemini unavailable ({str(last)[:160]})")

    def parse(self, question: str, dataset: str) -> dict:
        cfg = self.t.GenerateContentConfig(system_instruction=PARSE_PROMPT, temperature=0,
                                           response_mime_type="application/json", response_json_schema=PLAN_SCHEMA)
        return json.loads(self._gen(f"Current dataset: {dataset}\nQuestion: {question}", cfg))

    def word(self, question: str, bundle: dict) -> str:
        cfg = self.t.GenerateContentConfig(system_instruction=WORD_PROMPT, temperature=self.temperature)
        return self._gen(f"Question: {question}\n\nEvidence JSON:\n{json.dumps(slim(bundle), default=str)}", cfg)


# ------------------------------------------------------------------ rule fallbacks
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def rule_parse(q: str, dataset: str) -> dict:
    low = q.lower()
    ds = "openstack" if "openstack" in low else "bgl" if re.search(r"\bbgl\b|bluegene", low) else dataset
    ids = ID_RX.findall(q)
    if ids and ids[0].upper().startswith("OPENSTACK"):
        ds = "openstack"
    elif ids:
        ds = "bgl"
    intent = ("define" if re.search(r"\bwhat (is|are|does)\b|\bmean(s|ing)?\b|\bdefine\b", low) and not ids else
              "quality" if re.search(r"how (good|accurate|reliable|well)|\bprecision\b|\brecall\b|pr-auc|baseline|trust|\bweak\b|verdict|tested", low) else
              "summary" if re.search(r"summar|overview|what happened|status|list|how many", low) and not ids else "explain")
    year = "2017" if ds == "openstack" else "2005"
    dates = re.findall(r"\b(20\d\d-\d\d-\d\d(?:[ t]\d\d:\d\d)?)\b", q)
    for d, mon in re.findall(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*", low):
        dates.append(f"{'2006' if ds == 'bgl' and mon == 'jan' else year}-{MONTHS[mon]:02d}-{int(d):02d}")
    for mon, d in re.findall(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+(\d{1,2})\b", low):
        dates.append(f"{'2006' if ds == 'bgl' and mon == 'jan' else year}-{MONTHS[mon]:02d}-{int(d):02d}")
    comp = re.search(r"\b(R\d\d(?:-M\d)?|KERNEL|APP|DISCOVERY|LINKCARD|MMCS|HARDWARE|nova-[a-z]+|keystone|glance|neutron)\b", q, re.I)
    agent = next((a for k, a in (("predict", "prediction"), ("correlat", "correlation"), ("root cause", "correlation"),
                                 ("recommend", "recommendation"), ("action", "recommendation"), ("log analysis", "log_analysis"),
                                 ("anomal", "log_analysis"), ("detect", "log_analysis")) if k in low), None)
    term = None
    if intent == "define":
        m = re.search(r"(?:what (?:is|are|does)|meaning of|define)\s+(?:an?\s+|the\s+)?([^?]+)", low)
        term = m.group(1).strip() if m else q
    return {"dataset": ds, "intent": intent, "item_id": ids[0].upper() if ids else None,
            "time_from": dates[0] if dates else None, "time_to": dates[-1] if len(dates) > 1 else None,
            "component": comp.group(1) if comp else None, "agent": agent, "term": term}


def _pct(t: dict) -> str:
    f = (lambda v: f"{v:.0%}") if t.get("format") == "pct" else (lambda v: f"{v:.3g}")
    return f"{f(t['value'])} vs {f(t['baseline'])} for {t['baseline_name']}"


def template_answer(b: dict) -> str:
    if "explanation" in b:
        e = b["explanation"]
        inc = e["incident"]
        lines = [f"**Most likely root cause: {inc['root_cause']} at {inc['where']}** "
                 f"({inc['confidence']} confidence), incident {inc['id']} from {inc['start']}."]
        lines += [f"- **{c['agent']}:** {c['text']}" for c in e["reason_chain"]]
        p = b.get("proof", {}).get("correlation")
        if p:
            lines.append(f"\nHow far to trust it: High-confidence root causes were real {_pct(p)} in the held-out test.")
        return "\n".join(lines)
    if "summary" in b:
        s = b["summary"]
        c = s.get("counts", {})
        if not c.get("incidents"):
            return f"Nothing matched{': ' + b['found'] if b.get('found') else ''}. Try an incident id or a date."
        out = [f"{c['incidents']} incidents" + (f" between {s['period'][0][:16]} and {s['period'][1][:16]}" if s.get("period") else "")
               + f". By confidence: {c.get('by_confidence')}. Most common root causes: {c.get('by_root_cause')}."]
        out += [f"- {i['id']} ({i['start'][:16]}): {i['root_cause']} at {i['where']}, {i['severity']} severity, "
                f"{i['confidence']} confidence" for i in s.get("top_incidents", [])]
        return "\n".join(out)
    if "reports" in b:
        out = []
        for a, r in b["reports"].items():
            out.append(f"**{r.get('agent', a)}**")
            out += [f"- {t['name']}: {t.get('value')} vs {t.get('baseline')} ({t.get('baseline_name')}) - **{t.get('verdict')}**"
                    for t in r.get("tests", []) if t.get("baseline") is not None][:4]
        return "\n".join(out)
    if "docs" in b:
        d = b["docs"]
        g = "\n".join(f"- **{k}**: {v}" for k, v in d.get("glossary", {}).items())
        sec = d.get("sections", [])
        return g or (f"From {sec[0]['file']}:\n\n{sec[0]['text'][:900]}" if sec else "No documentation matched that term.")
    return "Nothing matched."


def slim(b: dict) -> dict:
    """The bundle without the heatmap matrices (the dashboard draws those; the LLM gets their meaning)."""
    out = json.loads(json.dumps(b, default=str))
    e = out.get("explanation")
    if e:
        e["heatmaps"] = [{"title": h["title"], "subtitle": h["subtitle"], "rows": h["rows"][:6],
                          **({"row_totals": h["row_totals"]} if "row_totals" in h else {})} for h in e.get("heatmaps", [])]
        e.pop("timeline", None)
        (e.get("risk") or {}).pop("levels", None)
    return out


def known_ids(b: dict) -> set[str]:
    text = json.dumps(b, default=str)
    return {i.upper() for i in ID_RX.findall(text)} | set(EVENT_RX.findall(text))


class Advisor:
    name = "advisor"

    def __init__(self, s: dict | None = None, llm=None):
        self.s = s if s is not None else settings()
        self._llm, self._llm_error = llm, None

    def llm(self):
        if self._llm is None and self._llm_error is None:
            try:
                self._llm = Gemini(self.s)
            except AdvisorError as e:
                self._llm_error = str(e)
        return self._llm

    def ask(self, question: str, dataset: str = "bgl", run_dir: str | Path | None = None) -> dict:
        t0, notes = time.time(), []
        llm = self.llm()
        parsed_by = "rules"
        raw = None
        if llm is not None:
            try:
                raw, parsed_by = llm.parse(question, dataset), f"LLM ({llm.used})"
            except (AdvisorError, ValueError) as e:
                notes.append(f"LLM parse unavailable, rules used: {e}")
        if raw is None:
            raw = rule_parse(question, dataset)
        plan = Plan.from_dict({**raw, "question": question})
        if plan.item_id and not ID_RX.fullmatch(plan.item_id):
            plan.item_id = None
        src = Source.replay(Path(run_dir), plan.dataset) if run_dir else Source.published(plan.dataset)
        bundle = gather(src, plan)                                   # the orchestrator collects; no LLM here
        answer, worded_by = None, "template"
        if llm is not None:
            try:
                answer, worded_by = llm.word(question, bundle), f"LLM ({llm.used})"
            except AdvisorError as e:
                notes.append(f"LLM wording unavailable, template used: {e}")
        if not answer:
            answer = template_answer(bundle)
        allowed = known_ids(bundle)
        cited = sorted({i.upper() for i in ID_RX.findall(answer)} | set(EVENT_RX.findall(answer)))
        unknown = [i for i in cited if i not in allowed]
        if unknown:                       # the LLM added an id the evidence does not hold: fall back to the template
            notes.append(f"the worded answer cited ids not in the evidence ({', '.join(unknown)}); template used instead")
            answer, worded_by = template_answer(bundle), "template"
        if self._llm_error:
            notes.append("no Gemini key: rules parsed the question and a template worded the answer")
        return {"question": question, "plan": bundle["plan"], "answer": answer, "evidence": bundle,
                "parsed_by": parsed_by, "worded_by": worded_by, "notes": notes,
                "seconds": round(time.time() - t0, 1)}

    def run(self, state: dict) -> dict:
        """LangGraph node: {"dataset", "question"?} -> {"advice": {dataset: answer}}."""
        ds = state["dataset"]
        q = state.get("question") or "Summarise the most important incidents and what to do about them."
        return {"advice": {ds: self.ask(q, ds, state.get("run_dir"))}}


if __name__ == "__main__":
    ds = sys.argv[1] if len(sys.argv) > 1 else "bgl"
    q = " ".join(sys.argv[2:]) or "What happened on 5 December?"
    r = Advisor().ask(q, ds)
    print(r["answer"])
    print(f"\n[parsed by {r['parsed_by']}, worded by {r['worded_by']}, {r['seconds']} s] plan: {r['plan']}")
    for n in r["notes"]:
        print("note:", n)
