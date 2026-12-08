"""Evidence collector: the orchestrator's answer to a question, built from the agents' own outputs.

The Advisor's LLM only turns a question into a `Plan` (what to look at) and, at the end, words the answer.
Everything in between is deterministic and lives here: for the incident the question is about, collect what
each agent found, link it by id, quote the log lines, and build the explanation heatmaps. No LLM decides
what caused anything; the reason chain is the agents' findings in order, each with the ids behind it.

    gather(Source.published("bgl"), Plan(dataset="bgl", intent="explain", item_id="BGL-C1197"))

Sources: the full run (data/published/<ds>) or a live replay run (data/live/<run>/<ds>), same table names.

Explanation heatmaps (explainable AI from the agents' own attributions, not a separate model):
- root_cause: candidate components x the six root-cause factors, cell = weight x factor value, so each
  row sums to that candidate's score (configs/correlation.yaml weights). Shows WHY the top cause won.
- messages: the message types (templates) that changed most around the incident x 5-minute bins, cell = how
  far that bin's count is above the hour before the incident. Shows WHAT in the logs lit up, and when.
- risk: the prediction model's per-feature contributions (logistic regression weight x value) for the
  affected component in the hour before the incident. Shows what pushed the risk up.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from functools import cached_property
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
PUBLISHED = ROOT / "data" / "published"
FACTORS = ["history", "burst", "earliest", "upstream", "severity", "impact"]
FACTOR_LABEL = {"history": "past culprit", "burst": "errors vs its own 24 h", "earliest": "abnormal first",
                "upstream": "others depend on it", "severity": "worst log level", "impact": "share of abnormal lines"}
SEV = {"High": 0, "Medium": 1, "Low": 2}
EVENT_FILES = {"bgl": "events_bgl.parquet", "openstack": "events.parquet"}


@dataclass
class Plan:
    """What the question asks for. The LLM fills this; nothing in it is a conclusion."""
    dataset: str = "bgl"
    intent: str = "explain"          # explain | summary | quality | define
    item_id: str | None = None       # anomaly / incident / recommendation / labelled failure id
    time_from: str | None = None
    time_to: str | None = None
    component: str | None = None     # service, rack, host text
    agent: str | None = None         # for intent quality
    term: str | None = None          # for intent define
    question: str = ""

    @classmethod
    def from_dict(cls, d: dict) -> "Plan":
        return cls(**{k: v for k, v in (d or {}).items() if k in cls.__dataclass_fields__ and v not in ("", None)})


def _j(v, default=None):
    if isinstance(v, str) and v[:1] in "[{":
        try:
            return json.loads(v)
        except ValueError:
            return default
    if v is None or (isinstance(v, float) and v != v):
        return default
    return v


def _ts(v) -> str | None:
    if v is None or (isinstance(v, float) and v != v):
        return None
    return str(pd.Timestamp(v))[:19]


def _hm(t) -> str:
    return pd.Timestamp(t).strftime("%d %b %H:%M")


class Source:
    """One set of agent outputs: the full run or one live replay."""

    def __init__(self, ds: str, folder: Path, events_file: Path | None, kind: str):
        self.ds, self.dir, self.events_file, self.kind = ds, Path(folder), events_file, kind

    @classmethod
    def published(cls, ds: str) -> "Source":
        ev = next((p for p in (ROOT / EVENT_FILES.get(ds, ""), ROOT.parent / EVENT_FILES.get(ds, "")) if p.is_file()), None)
        return cls(ds, PUBLISHED / ds, ev, "full run")

    @classmethod
    def replay(cls, run_dir: Path, ds: str) -> "Source":
        return cls(ds, Path(run_dir) / ds, Path(run_dir) / "events.parquet", "live replay")

    def _t(self, *names) -> pd.DataFrame:
        for n in names:
            p = self.dir / n
            if p.exists():
                return pd.read_parquet(p)
        return pd.DataFrame()

    @cached_property
    def anomalies(self):
        return self._t("anomalies.parquet")

    @cached_property
    def incidents(self):
        return self._t("rca.parquet")

    @cached_property
    def predictions(self):
        p = self._t("predictions.parquet")
        if len(p):
            p["as_of"] = pd.to_datetime(p["as_of"])
        return p

    @cached_property
    def recommendations(self):
        return self._t("recommendations.parquet")

    @cached_property
    def failures(self):
        return self._t("ground_truth.parquet", "incidents.parquet")

    @cached_property
    def lines(self) -> dict:
        """event_id -> line, for evidence quotes: published evidence lines, else read from the events file."""
        p = PUBLISHED / self.ds / "events.json"
        return json.loads(p.read_text(encoding="utf-8")) if self.kind == "full run" and p.exists() else {}

    def events_between(self, start, end, columns=("event_id", "ts", "level", "severity", "service", "host",
                                                   "template_id", "template", "message")) -> pd.DataFrame:
        if self.events_file is None or not Path(self.events_file).exists():
            return pd.DataFrame(columns=list(columns))
        import pyarrow.parquet as pq
        have = set(pq.read_schema(self.events_file).names)
        df = pd.read_parquet(self.events_file, columns=[c for c in columns if c in have],
                             filters=[("ts", ">=", pd.Timestamp(start)), ("ts", "<", pd.Timestamp(end))])
        return df.sort_values("ts")

    def quote(self, ids: list[str], k: int = 8) -> list[dict]:
        ids = [i for i in dict.fromkeys(ids or []) if isinstance(i, str)][:k * 3]
        out = [{"event_id": i, **{c: self.lines[i].get(c) for c in ("ts", "level", "service", "host", "message")}}
               for i in ids if i in self.lines]
        missing = [i for i in ids if i not in self.lines]
        if missing and self.events_file is not None and Path(self.events_file).exists():
            df = pd.read_parquet(self.events_file, columns=["event_id", "ts", "level", "service", "host", "message"],
                                 filters=[("event_id", "in", missing[:40])])
            out += [{**r, "ts": _ts(r["ts"])} for r in df.to_dict("records")]
        order = {i: n for n, i in enumerate(ids)}
        out.sort(key=lambda r: order.get(r["event_id"], 1e9))
        return out[:k]


# ------------------------------------------------------------------ finding the incident
ID_RX = re.compile(r"\b(?:BGL|OPENSTACK)-[A-Z0-9][A-Z0-9-]*\d\b", re.I)


def resolve(src: Source, plan: Plan) -> tuple[pd.Series | None, str]:
    """The incident a plan is about, and how it was found."""
    inc = src.incidents
    if inc.empty:
        return None, "this run has no incidents"
    iid = (plan.item_id or "").upper().strip()
    if iid:
        if iid in set(inc["rca_id"]):
            return inc[inc["rca_id"] == iid].iloc[0], f"incident {iid}"
        if re.search(r"-A\d+-R\d+$", iid) and not src.recommendations.empty:
            r = src.recommendations[src.recommendations["rec_id"] == iid]
            if len(r) and isinstance(r.iloc[0]["incident_id"], str):
                return inc[inc["rca_id"] == r.iloc[0]["incident_id"]].iloc[0], f"incident of action {iid}"
            iid = iid.rsplit("-R", 1)[0]
        if re.search(r"-A\d+$", iid):
            m = inc[inc["anomaly_ids"].astype(str).str.contains(iid, regex=False)]
            if len(m):
                return m.iloc[0], f"incident containing anomaly {iid}"
        if "-GT-" in iid and not src.failures.empty:
            f = src.failures[src.failures["incident_id"] == iid]
            if len(f):
                plan.time_from, plan.time_to = _ts(f.iloc[0]["start"]), _ts(f.iloc[0]["end"])
    m = inc.copy()
    s, e = pd.to_datetime(m["start"]), pd.to_datetime(m["end"])
    why = []
    if plan.time_from or plan.time_to:
        t0 = pd.Timestamp(plan.time_from or plan.time_to) - pd.Timedelta("15min")
        t1 = pd.Timestamp(plan.time_to or plan.time_from) + (pd.Timedelta("1D") if len(plan.time_to or plan.time_from or "") <= 10
                                                             else pd.Timedelta("15min"))
        m = m[(s <= t1) & (e >= t0)]
        why.append(f"between {_hm(t0)} and {_hm(t1)}")
    if plan.component:
        txt = (m["top_cause"].astype(str) + " " + m["top_cause_location"].astype(str) + " " + m["services"].astype(str)
               + " " + m["racks"].astype(str) + " " + m["hosts"].astype(str)).str.lower()
        m = m[txt.str.contains(re.escape(plan.component.lower()))]
        why.append(f"involving {plan.component}")
    if m.empty:
        return None, "no incident " + " ".join(why) if why else "no incident matches"
    m = m.assign(_s=m["severity"].map(SEV), _c=m["confidence"].map(SEV)).sort_values(["_s", "_c", "top_score"],
                                                                                        ascending=[True, True, False])
    return m.iloc[0], f"the most severe incident {' '.join(why)}".strip()


# ------------------------------------------------------------------ heatmaps
def weights() -> dict:
    cfg = yaml.safe_load((ROOT / "configs" / "correlation.yaml").read_text(encoding="utf-8"))
    return cfg["defaults"]["weights"]


def heat_root_cause(causes: list[dict]) -> dict | None:
    if not causes:
        return None
    w = weights()
    rows = [c["component"] for c in causes[:5]]
    vals = [[round(w.get(f, 0) * float((c.get("factors") or {}).get(f, 0) or 0), 3) for f in FACTORS] for c in causes[:5]]
    raw = [[round(float((c.get("factors") or {}).get(f, 0) or 0), 3) for f in FACTORS] for c in causes[:5]]
    return {"id": "root_cause", "title": "Why this root cause",
            "subtitle": "Each candidate's score split into its six factors (weight x factor value); a row sums to its score",
            "rows": rows, "cols": [FACTOR_LABEL[f] for f in FACTORS], "values": vals, "raw": raw,
            "row_totals": [round(sum(v), 3) for v in vals], "scale": "contribution"}


def heat_messages(src: Source, start, end, top: int = 10) -> dict | None:
    s, e = pd.Timestamp(start), pd.Timestamp(end)
    lo, hi = s - pd.Timedelta("60min"), max(e, s + pd.Timedelta("10min")) + pd.Timedelta("30min")
    ev = src.events_between(lo, hi, ("ts", "template_id", "template", "severity"))
    if ev.empty:
        return None
    ev["bin"] = pd.to_datetime(ev["ts"]).dt.floor("5min")
    bins = pd.date_range(lo.floor("5min"), hi.floor("5min"), freq="5min")
    tab = ev.groupby(["template_id", "bin"]).size().unstack(fill_value=0).reindex(columns=bins, fill_value=0)
    before = tab.loc[:, tab.columns < s.floor("5min")]
    during = tab.loc[:, (tab.columns >= s.floor("5min")) & (tab.columns <= e)]
    base = before.mean(axis=1) if before.shape[1] else pd.Series(0, index=tab.index)
    sev = ev.groupby("template_id")["severity"].max()
    lift = (during.max(axis=1) if during.shape[1] else tab.max(axis=1)) - base
    pick = lift.sort_values(ascending=False).head(top).index
    pick = [p for p in pick if lift[p] > 0] or list(tab.sum(axis=1).sort_values(ascending=False).head(top).index)
    names = ev.drop_duplicates("template_id").set_index("template_id")["template"]
    vals = np.log1p(np.maximum(tab.loc[pick].to_numpy(float) - base.loc[pick].to_numpy(float)[:, None], 0))
    lvl = {0: "INFO", 1: "WARN", 2: "ERROR", 3: "ERROR", 4: "FATAL"}
    return {"id": "messages", "title": "What lit up in the logs",
            "subtitle": "Message types that rose most during the incident, per 5 minutes; colour = count above "
                        "the hour before (log scale). The band marks the incident.",
            "rows": [str(names.get(p, p))[:90] for p in pick], "row_tags": [lvl.get(int(sev.get(p, 0)), "") for p in pick],
            "cols": [b.strftime("%H:%M") for b in bins], "values": np.round(vals, 2).tolist(),
            "counts": tab.loc[pick].astype(int).to_numpy().tolist(),
            "mark": [int((bins < s.floor("5min")).sum()), int((bins <= e).sum()) - 1], "scale": "log_count"}


def heat_risk(src: Source, inc: pd.Series) -> tuple[dict | None, dict]:
    p = src.predictions
    if p.empty:
        return None, {}
    s = pd.Timestamp(inc["start"])
    racks = list((_j(inc["racks"], {}) or {}).keys())[:3]
    svcs = list((_j(inc["services"], {}) or {}).keys())[:3]
    win = p[(p["as_of"] >= s - pd.Timedelta("60min")) & (p["as_of"] <= s)]
    cand = win[((win["scope"] == "rack") & win["scope_value"].isin(racks)) |
               ((win["scope"] == "service") & win["scope_value"].isin(svcs)) | (win["scope"] == "all")]
    if cand.empty:
        return None, {"note": "no risk scores in the hour before (the prediction agent only scores after its training period)"}
    best = cand.sort_values("risk_score", ascending=False).iloc[0]
    comp = cand[(cand["scope"] == best["scope"]) & (cand["scope_value"] == best["scope_value"])].sort_values("as_of")
    hi = comp[comp["risk_level"] == "High"]
    info = {"component": f"{best['scope']}:{best['scope_value']}", "peak_risk": round(float(best["risk_score"]), 3),
            "peak_level": best["risk_level"], "peak_at": _ts(best["as_of"]),
            "first_high_at": _ts(hi["as_of"].min()) if len(hi) else None,
            "lead_minutes": round((s - hi["as_of"].min()).total_seconds() / 60) if len(hi) else None,
            "levels": comp[["as_of", "risk_score", "risk_level"]].assign(as_of=comp["as_of"].astype(str)).to_dict("records")}
    feats, cols, cells = [], [], {}
    for r in comp.itertuples():
        cols.append(pd.Timestamp(r.as_of).strftime("%H:%M"))
        for f in _j(r.top_factors, []) or []:
            name = str(f.get("feature", ""))
            name = "which component" if name.startswith("component_") else name
            if name not in feats:
                feats.append(name)
            cells[(name, len(cols) - 1)] = cells.get((name, len(cols) - 1), 0) + float(f.get("contribution") or 0)
    if not feats:
        return None, info
    vals = [[round(cells.get((f, j), 0.0), 3) for j in range(len(cols))] for f in feats]
    return ({"id": "risk", "title": "What pushed the risk up",
             "subtitle": f"Prediction model's top factor contributions for {info['component']} in the hour before "
                         "(blank = not among the top 3 that time)", "rows": feats, "cols": cols, "values": vals,
             "scale": "contribution"}, info)


# ------------------------------------------------------------------ the bundle
def agent_proof(ds: str) -> dict:
    """One held-out result per agent, so every claim comes with how far to trust it."""
    pick = {"log_analysis": "Flagged windows that are real", "correlation": "High confidence means real",
            "prediction": "Beats chance (PR-AUC)", "recommendation": "High priority is real"}
    out = {}
    for agent, name in pick.items():
        p = PUBLISHED / ds / "agents" / f"{agent}.json"
        if not p.exists():
            continue
        t = next((t for t in json.loads(p.read_text(encoding="utf-8")).get("tests", []) if t["name"] == name), None)
        if t:
            out[agent] = {k: t.get(k) for k in ("name", "value", "baseline", "baseline_name", "verdict", "lift", "format")}
    return out


def explain(src: Source, inc: pd.Series) -> dict:
    ds = src.ds
    a_ids = _j(inc["anomaly_ids"], []) or []
    an = src.anomalies[src.anomalies["anomaly_id"].isin(a_ids)] if not src.anomalies.empty else pd.DataFrame()
    causes = _j(inc["root_causes"], []) or []
    top = causes[0] if causes else {}
    rec = src.recommendations
    if not rec.empty:
        rec = rec[(rec["incident_id"] == inc["rca_id"]) | rec["source_id"].isin(a_ids)]
        rec = rec.assign(_p=rec["priority"].map(SEV)).sort_values(["_p", "rank"]).drop_duplicates("action").head(5)
    s, e = pd.Timestamp(inc["start"]), pd.Timestamp(inc["end"])
    fail = src.failures
    if not fail.empty:
        fs, fe = pd.to_datetime(fail["start"]), pd.to_datetime(fail["end"])
        fail = fail[(fs <= e + pd.Timedelta("15min")) & (fe >= s - pd.Timedelta("15min"))]
    risk_map, risk = heat_risk(src, inc)

    anomalies = [{"id": r["anomaly_id"], "severity": r["severity"], "start": _ts(r["start"]), "signal": r.get("signal"),
                  "detector": r.get("detector"), "explanation": r.get("explanation"),
                  "why_severe": (_j(r.get("severity_breakdown"), []) or [])[:4]}
                 for r in an.sort_values("start").to_dict("records")]
    actions = [{"id": r.rec_id, "priority": r.priority, "action_type": r.action_type, "action": r.action,
                "approval_required": bool(r.approval_required), "confidence": round(float(r.confidence), 3),
                "recovery_s": None if r.expected_recovery_s != r.expected_recovery_s else float(r.expected_recovery_s),
                "wrong_if": r.invalidated_if} for r in rec.itertuples()] if not rec.empty else []
    loc = inc["top_cause_location"]
    chain = []
    if anomalies:
        worst = min(anomalies, key=lambda x: SEV.get(x["severity"], 3))
        chain.append({"agent": "Log Analysis", "ids": [x["id"] for x in anomalies],
                      "text": f"From {_hm(s)}, {len(anomalies)} anomal{'y' if len(anomalies) == 1 else 'ies'} were flagged "
                              f"(worst: {worst['severity']}, {worst['explanation']})."})
    if top:
        chain.append({"agent": "Correlation", "ids": [inc["rca_id"]],
                      "text": f"They form incident {inc['rca_id']}. Most likely root cause: {top.get('component')} at {loc} "
                              f"(score {float(top.get('score', 0)):.2f}, {inc['confidence']} confidence). "
                              f"Why: {str(top.get('explanation', '')).split(': ', 1)[-1]}"})
        others = [c["component"] for c in causes[1:3]]
        if others:
            chain[-1]["text"] += f" Other candidates scored lower: {', '.join(others)}."
    if risk.get("first_high_at"):
        lead = (f"for the whole hour before the incident" if risk["lead_minutes"] >= 55
                else f"from {_hm(risk['first_high_at'])}, {risk['lead_minutes']} min before the incident")
        chain.append({"agent": "Prediction", "ids": [],
                      "text": f"The prediction agent had {risk['component']} at High risk {lead} "
                              f"(peak {risk['peak_risk']:.0%} chance of a failure within 30 min)."})
    elif risk.get("peak_level"):
        chain.append({"agent": "Prediction", "ids": [],
                      "text": f"Risk for {risk['component']} peaked at {risk['peak_level']} ({risk['peak_risk']:.0%}) "
                              "in the hour before: no High warning this time."})
    elif risk.get("note"):
        chain.append({"agent": "Prediction", "ids": [], "text": risk["note"].capitalize() + "."})
    if actions:
        a = actions[0]
        chain.append({"agent": "Recommendation", "ids": [a["id"]],
                      "text": f"First action ({a['priority']} priority, {a['action_type']}): {a['action']}"
                              + (" Needs human approval." if a["approval_required"] else "")})
    if len(fail):
        f = fail.iloc[0]
        chain.append({"agent": "Check (labels)", "ids": [f["incident_id"]],
                      "text": f"The dataset's labels confirm a real failure here ({f.get('label_type') or 'labelled'} at "
                              f"{_hm(f['start'])}). Labels are used only to check the agents, never by them."})
    else:
        chain.append({"agent": "Check (labels)", "ids": [],
                      "text": "No labelled failure overlaps this incident, so it may be a false alarm or an unlabelled problem."})
    ev_ids = (_j(top.get("evidence_event_ids"), None) or top.get("evidence_event_ids") or []) + (_j(inc["evidence_event_ids"], []) or [])
    return {
        "incident": {"id": inc["rca_id"], "start": _ts(s), "end": _ts(e), "severity": inc["severity"],
                     "confidence": inc["confidence"], "root_cause": inc["top_cause"], "where": loc,
                     "score": float(inc["top_score"]) if inc["top_score"] == inc["top_score"] else None,
                     "explanation": inc["explanation"], "also_check": _j(inc["suspected_dependencies"], []),
                     "services": _j(inc["services"], {}), "racks": _j(inc["racks"], {})},
        "anomalies": anomalies,
        "root_causes": [{"component": c.get("component"), "score": c.get("score"), "factors": c.get("factors"),
                         "explanation": c.get("explanation")} for c in causes[:5]],
        "risk": risk, "actions": actions,
        "labelled_failure": None if not len(fail) else {"id": fail.iloc[0]["incident_id"], "type": fail.iloc[0].get("label_type"),
                                                         "start": _ts(fail.iloc[0]["start"])},
        "reason_chain": chain,
        "evidence_lines": src.quote([i for i in ev_ids if isinstance(i, str)], 8),
        "heatmaps": [h for h in (heat_root_cause(causes), heat_messages(src, s, e), risk_map) if h],
        "timeline": (_j(inc["timeline"], []) or [])[:12],
    }


def summary(src: Source, plan: Plan) -> dict:
    inc = src.incidents
    if inc.empty:
        return {"counts": {}}
    s = pd.to_datetime(inc["start"])
    m = pd.Series(True, index=inc.index)
    if plan.time_from:
        m &= s >= pd.Timestamp(plan.time_from)
    if plan.time_to:
        m &= s <= pd.Timestamp(plan.time_to) + (pd.Timedelta("1D") if len(plan.time_to) <= 10 else pd.Timedelta(0))
    sel = inc[m]
    top = sel.assign(_s=sel["severity"].map(SEV), _c=sel["confidence"].map(SEV)).sort_values(["_c", "_s", "top_score"],
                                                                                            ascending=[True, True, False]).head(5)
    a = src.anomalies
    return {"period": [_ts(s[m].min()), _ts(s[m].max())] if m.any() else None,
            "counts": {"incidents": int(len(sel)), "by_confidence": sel["confidence"].value_counts().to_dict(),
                       "by_root_cause": sel["top_cause"].value_counts().head(5).to_dict(),
                       "anomalies": int(len(a)) if plan.time_from is None else None},
            "top_incidents": [{"id": r.rca_id, "start": _ts(r.start), "severity": r.severity, "confidence": r.confidence,
                               "root_cause": r.top_cause, "where": r.top_cause_location} for r in top.itertuples()]}


def gather(src: Source, plan: Plan) -> dict:
    """The orchestrator's evidence bundle for one question."""
    out = {"plan": asdict(plan), "source": src.kind, "dataset": src.ds, "proof": agent_proof(src.ds)}
    from backend.advisor.tools import AGENTS, Store
    st = Store()
    if plan.intent in ("quality", "define", "summary") and not plan.item_id:
        ov = st.overview(src.ds)                    # dataset size and each agent's headline counts (published full run)
        out["dataset_facts"] = {k: ov.get(k) for k in ("events", "labelled_failures", "start", "end", "results_beating_baseline")}
        out["dataset_facts"]["agent_counts"] = {a: v.get("kpis") for a, v in (ov.get("agents") or {}).items()}
    if plan.intent in ("quality", "define"):
        if plan.intent == "quality":
            agents = [plan.agent] if plan.agent else ["log_analysis", "correlation", "prediction", "recommendation"]
            out["reports"] = {a: {k: v for k, v in st.agent_report(src.ds, a).items() if k in ("agent", "role", "tests", "notes")}
                              for a in agents}
        else:
            out["docs"] = st.docs(plan.term or plan.question)
            words = [w for w in re.findall(r"[a-z0-9]+", (plan.term or plan.question).lower()) if len(w) > 3]
            notes = []                              # the agents' own notes and tests that mention the term
            for a in (x for x in AGENTS if x not in ("orchestrator", "advisor")):
                r = st.agent_report(src.ds, a)
                for n in r.get("notes", []) if isinstance(r, dict) else []:
                    if sum(w in n.lower() for w in words) >= max(1, len(words) // 2):
                        notes.append({"agent": a, "note": n})
            out["report_notes"] = notes[:6]
        return out
    if plan.intent == "summary" and not plan.item_id and not plan.component:
        out["summary"] = summary(src, plan)
        return out
    inc, how = resolve(src, plan)
    out["found"] = how
    if inc is None:
        out["summary"] = summary(src, plan)
        return out
    out["explanation"] = explain(src, inc)
    return out
