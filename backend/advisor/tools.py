"""Read-only tools the Advisor's LLM can call. Every fact the Advisor states comes from one of these.

They read only data/published/ (what the dashboard shows) and the project's Markdown docs, so the
Advisor sees exactly what the panel sees, never the labels' answer key beyond what is published.
Each tool returns a small JSON-able dict; long results are cut (and say so) to fit the model.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
MAX_ROWS = 25

# kind -> (parquet file, id column, time column, columns shown in search results)
TABLES = {
    "anomalies": ("anomalies.parquet", "anomaly_id", "start",
                  ["anomaly_id", "severity", "start", "end", "signal", "detector", "scope", "scope_value",
                   "services", "racks", "explanation"]),
    "incidents": ("rca.parquet", "rca_id", "start",
                  ["rca_id", "severity", "confidence", "start", "end", "top_cause", "top_cause_location",
                   "top_score", "n_anomalies", "explanation"]),
    "predictions": ("predictions.parquet", None, "as_of",
                    ["as_of", "scope", "scope_value", "risk_level", "risk_score", "top_factors"]),
    "recommendations": ("recommendations.parquet", "rec_id", "as_of",
                        ["rec_id", "priority", "confidence", "as_of", "category", "action_type", "action", "target",
                         "approval_required", "source_kind", "source_id", "incident_id"]),
    "failures": ("ground_truth.parquet", "incident_id", "start",
                 ["incident_id", "start", "end", "label_type", "services", "hosts", "n_events"]),
}
TEXT_COLS = ["explanation", "action", "category", "top_cause", "top_cause_location", "scope_value", "services",
             "racks", "hosts", "signal", "label_type", "target", "reason"]
AGENTS = ["log_analysis", "correlation", "prediction", "recommendation"]

GLOSSARY = {
    "pr-auc": "Precision-recall AUC: how well a score ranks the rare positive cases (windows before a failure) "
              "above the rest. Random guessing scores the positive rate (about 0.011 on BGL); 1.0 is perfect.",
    "roc-auc": "Chance that a random positive case is scored above a random negative one. 0.5 = coin flip, 1.0 = perfect.",
    "precision": "Of the alerts raised, the share that were real failures.",
    "recall": "Of the real failures, the share that got an alert.",
    "lift": "Our number divided by the baseline's. A test passes at 1.25x or more.",
    "chance": "What random guessing would score on the same data: the baseline every result must beat.",
    "baseline": "A simple rule any team could use (chance, 'parts that often fail', current error rate). "
                "Each result is compared with one.",
    "held-out": "A later time period the model never saw while training. Results are reported there only.",
    "verdict": "pass = at least 1.25x better than the baseline (or +0.10 on a percentage); weak = better but less; "
               "fail = not better; info = no fair baseline, shown for information.",
    "definition of done": "Each agent's checklist from its playbook (playbooks/*.md). Pass, Fail, or Unverified "
                          "when the data cannot check it.",
    "isolation forest": "Unsupervised detector: random splits isolate unusual 5-minute windows quickly. Catches odd "
                        "mixes of message types even when no single number spikes. Flags the strangest ~2%.",
    "z-score": "Statistical detector: how many standard deviations a window's count is from its recent normal.",
    "novelty": "Detector that flags message types (templates) never seen before.",
    "gate": "Agent 1's false-alarm filter: a flag becomes an anomaly only with enough supporting signals.",
    "template": "A message type found by Drain3: the log text with variable parts replaced by <*>.",
    "event_id": "Unique id of one original log line ('<dataset>:<file>:<line>'). Every claim cites these.",
    "confidence": "How sure an agent is (High/Medium/Low). Tested: High-confidence results are real far more often.",
    "severity": "How bad an anomaly or incident is (High/Medium/Low), from error level, spread and duration.",
    "component base rate": "Baseline that ranks each part by how often it failed in training ('this part often fails').",
}


def _clip(v, n=400):
    s = v if isinstance(v, str) else json.dumps(v, default=str)
    return s if len(s) <= n else s[:n] + "…"


class Store:
    """Lazy, cached access to data/published/<dataset>/."""

    def __init__(self, published: Path | str | None = None, docs_root: Path | str | None = None):
        self.base = Path(published) if published else ROOT / "data" / "published"
        self.docs_root = Path(docs_root) if docs_root else ROOT

    # ---------------------------------------------------------------- loading
    def _json(self, rel: str, default=None):
        p = self.base / rel
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default

    @lru_cache(maxsize=32)
    def table(self, ds: str, kind: str) -> pd.DataFrame:
        f = TABLES[kind][0]
        p = self.base / ds / f
        return pd.read_parquet(p) if p.exists() else pd.DataFrame()

    @lru_cache(maxsize=4)
    def events(self, ds: str) -> dict:
        return self._json(f"{ds}/events.json", {}) or {}

    @lru_cache(maxsize=4)
    def windows(self, ds: str) -> pd.DataFrame:
        p = self.base / ds / "windows.parquet"
        return pd.read_parquet(p, columns=["window_start", "n_events", "n_error", "n_warn", "n_fatal",
                                           "n_new_templates", "flag", "incident"]) if p.exists() else pd.DataFrame()

    @lru_cache(maxsize=4)
    def episodes(self, ds: str) -> dict:
        rows = self._json(f"{ds}/agents/prediction.findings.json", []) or []
        return {r["id"]: r for r in rows if isinstance(r, dict) and r.get("id")}

    def datasets(self) -> list[str]:
        idx = self._json("index.json", {}) or {}
        return [d["id"] for d in idx.get("datasets", [])]

    def _check_ds(self, ds: str) -> str | None:
        known = self.datasets()
        return None if ds in known else f"unknown dataset '{ds}'; available: {known}"

    # ---------------------------------------------------------------- tools
    def list_datasets(self) -> dict:
        idx = self._json("index.json", {}) or {}
        return {"published_at": idx.get("published_at"),
                "datasets": [{k: d.get(k) for k in ("id", "name", "domain", "labels")} |
                             {"agents": {a: {k: v for k, v in s.items() if k in ("status", "pass", "weak", "fail", "playbook")}
                                         for a, s in d.get("agents", {}).items()}}
                             for d in idx.get("datasets", [])]}

    def overview(self, dataset: str) -> dict:
        if err := self._check_ds(dataset):
            return {"error": err}
        o = self._json(f"{dataset}/overview.json", {}) or {}
        out = {k: o.get(k) for k in ("name", "domain", "labels", "events", "start", "end", "templates", "window",
                                     "levels", "services")}
        out["labelled_failures"] = len(o.get("incidents", []))
        reps = {a: self._json(f"{dataset}/agents/{a}.json") for a in AGENTS}
        out["agents"] = {a: {"status": r.get("status"), "summary": r.get("summary"),
                             "kpis": {k["label"]: k["value"] for k in r.get("kpis", [])}}
                         for a, r in reps.items() if r}
        judged = [t for r in reps.values() if r for t in r.get("tests", []) if t.get("verdict") in ("pass", "weak", "fail")]
        out["results_beating_baseline"] = f"{sum(t['verdict'] == 'pass' for t in judged)} / {len(judged)}"
        return out

    def agent_report(self, dataset: str, agent: str) -> dict:
        if err := self._check_ds(dataset):
            return {"error": err}
        if agent not in AGENTS:
            return {"error": f"unknown agent '{agent}'; one of {AGENTS}"}
        r = self._json(f"{dataset}/agents/{agent}.json")
        if not r:
            return {"error": f"no report for {agent} on {dataset}"}
        vis = []
        for v in r.get("visuals", []):
            item = {"chart": v.get("title"), "what_it_shows": v.get("subtitle")}
            if v.get("kind") == "bars":
                item["bars"] = [{k: x.get(k) for k in ("label", "value", "baseline", "note") if x.get(k) is not None}
                                for x in v.get("rows", [])[:15]]
            else:
                item["thresholds"] = v.get("thresholds")
            vis.append(item)
        pb = r.get("playbook") or {}
        return {"agent": r.get("name"), "role": r.get("role"), "status": r.get("status"),
                "ran_seconds": r.get("seconds"),
                "kpis": [{"label": k["label"], "value": k["value"], "hint": k.get("hint")} for k in r.get("kpis", [])],
                "tests": [{k: t.get(k) for k in ("name", "question", "value", "baseline", "baseline_name",
                                                  "higher_is_better", "verdict", "lift", "note") if t.get(k) is not None}
                          for t in r.get("tests", [])],
                "definition_of_done": {"summary": pb.get("summary"),
                                       "checks": [{k: c.get(k) for k in ("check", "status", "evidence")}
                                                  for c in pb.get("checks", [])]},
                "integrity_checks": [{k: c.get(k) for k in ("name", "status", "detail")} for c in r.get("checks", [])],
                "charts": vis, "notes": r.get("notes", []),
                "findings_count": (r.get("findings") or {}).get("count")}

    def search(self, dataset: str, kind: str, severity: str | None = None, confidence: str | None = None,
               priority: str | None = None, risk_level: str | None = None, text: str | None = None,
               date_from: str | None = None, date_to: str | None = None, sort: str = "newest",
               limit: int = 10) -> dict:
        if err := self._check_ds(dataset):
            return {"error": err}
        if kind not in TABLES:
            return {"error": f"kind must be one of {list(TABLES)}"}
        df = self.table(dataset, kind)
        if df.empty:
            return {"kind": kind, "total": 0, "rows": []}
        _, _, tcol, cols = TABLES[kind]
        m = pd.Series(True, index=df.index)
        for col, val in (("severity", severity), ("confidence", confidence), ("priority", priority),
                         ("risk_level", risk_level)):
            if val and col in df and df[col].dtype == object:     # recommendation confidence is a number: skip
                m &= df[col].astype(str).str.lower() == val.lower()
        if text:
            hay = pd.Series("", index=df.index)
            for c in TEXT_COLS:
                if c in df:
                    hay = hay + " " + df[c].astype(str)
            for word in text.lower().split():
                m &= hay.str.lower().str.contains(re.escape(word), na=False)
        t = pd.to_datetime(df[tcol])
        if date_from:
            m &= t >= pd.Timestamp(date_from)
        if date_to:
            m &= t <= pd.Timestamp(date_to) + (pd.Timedelta("1D") if len(date_to) <= 10 else pd.Timedelta(0))
        hit = df[m]
        score = {"incidents": "top_score", "predictions": "risk_score", "recommendations": "priority_score",
                 "anomalies": "score_pct"}.get(kind)
        if sort == "oldest":
            hit = hit.sort_values(tcol)
        elif sort == "highest" and score in hit:
            hit = hit.sort_values(score, ascending=False)
        else:
            hit = hit.sort_values(tcol, ascending=False)
        n = max(1, min(int(limit or 10), MAX_ROWS))
        rows = [{c: _clip(r[c], 300) if isinstance(r[c], str) else r[c] for c in cols if c in hit}
                for r in hit.head(n).to_dict("records")]
        counts = {}
        for c in ("severity", "confidence", "priority", "risk_level"):
            if c in hit and hit[c].dtype == object:
                counts[c] = hit[c].value_counts().to_dict()
        return {"kind": kind, "total": int(len(hit)), "showing": len(rows), "breakdown": counts,
                "rows": json.loads(pd.DataFrame(rows).to_json(orient="records", date_format="iso")) if rows else []}

    def get_item(self, dataset: str, item_id: str) -> dict:
        if err := self._check_ds(dataset):
            return {"error": err}
        item_id = item_id.strip()
        for kind, (_, idcol, _, _) in TABLES.items():
            if not idcol:
                continue
            df = self.table(dataset, kind)
            if df.empty or idcol not in df:
                continue
            hit = df[df[idcol] == item_id]
            if hit.empty:
                continue
            row = json.loads(hit.head(1).to_json(orient="records", date_format="iso"))[0]
            for k, v in list(row.items()):
                if isinstance(v, str) and v[:1] in "[{":
                    try:
                        row[k] = json.loads(v)
                    except ValueError:
                        pass
            ev = row.get("evidence_event_ids") or []
            row["evidence_event_ids"] = ev[:12] + ([f"... {len(ev) - 12} more"] if len(ev) > 12 else [])
            if kind == "incidents" and isinstance(row.get("timeline"), list):
                row["timeline"] = row["timeline"][:12]
            out = {"kind": kind, "item": row, "related": self._related(dataset, kind, item_id, row)}
            s = json.dumps(out, default=str)
            if len(s) > 9000:
                out["item"] = {k: (_clip(v, 600) if not isinstance(v, (int, float, type(None))) else v)
                               for k, v in row.items()}
                out["note"] = "long fields were cut"
            return out
        ep = self.episodes(dataset).get(item_id)          # Agent 3's High-risk episodes (dashboard only)
        if ep:
            s = json.dumps(ep, default=str)
            return {"kind": "prediction_episode",
                    "item": json.loads(s) if len(s) <= 9000 else {k: _clip(v, 500) for k, v in ep.items()}}
        return {"error": f"no item with id '{item_id}' in {dataset}. Ids look like BGL-A00233 (anomaly), "
                         "BGL-C1262 (incident), BGL-GT-0397 (labelled failure) or a rec_id. Use search to find one."}

    def _related(self, ds, kind, item_id, row) -> dict:
        rel = {}
        recs = self.table(ds, "recommendations")
        inc = self.table(ds, "incidents")
        if kind == "incidents" and not recs.empty:
            r = recs[recs["incident_id"] == item_id].sort_values("rank")
            rel["recommended_actions"] = r[["rec_id", "priority", "action", "approval_required"]].head(6).to_dict("records")
        if kind == "anomalies":
            if not inc.empty:
                i = inc[inc["anomaly_ids"].astype(str).str.contains(item_id, regex=False)]
                rel["incident"] = i["rca_id"].head(3).tolist()
            if not recs.empty:
                r = recs[recs["source_id"] == item_id].sort_values("rank")
                rel["recommended_actions"] = r[["rec_id", "priority", "action"]].head(6).to_dict("records")
        if kind == "failures" and not inc.empty:
            s, e = pd.Timestamp(row["start"]), pd.Timestamp(row["end"])
            pad = pd.Timedelta("15min")
            hit = inc[(pd.to_datetime(inc["start"]) <= e + pad) & (pd.to_datetime(inc["end"]) >= s - pad)]
            rel["overlapping_incidents"] = hit[["rca_id", "confidence", "top_cause", "top_cause_location"]].head(5).to_dict("records")
            ew = self.base / ds / "early_warnings.parquet"
            if ew.exists():
                w = pd.read_parquet(ew)
                w = w[w["incident_id"] == item_id]
                rel["early_warnings"] = json.loads(w.head(5).to_json(orient="records", date_format="iso"))
        return rel

    def log_lines(self, dataset: str, event_ids: list[str]) -> dict:
        if err := self._check_ds(dataset):
            return {"error": err}
        ev = self.events(dataset)
        ids = [str(i) for i in (event_ids or [])][:20]
        found = {i: {k: ev[i].get(k) for k in ("ts", "level", "service", "host", "message")} for i in ids if i in ev}
        missing = [i for i in ids if i not in ev]
        out = {"lines": found}
        if missing:
            out["not_published"] = missing
            out["note"] = "Only evidence lines (plus 10 either side) are published, not the full log."
        return out

    def count(self, dataset: str, kind: str, group_by: str, date_from: str | None = None,
              date_to: str | None = None) -> dict:
        """Counts per group. kind 'windows' sums log/error lines per day/week/month instead."""
        if err := self._check_ds(dataset):
            return {"error": err}
        if kind == "windows":
            w = self.windows(dataset)
            if w.empty:
                return {"error": "no windows published"}
            t = pd.to_datetime(w["window_start"])
            m = pd.Series(True, index=w.index)
            if date_from:
                m &= t >= pd.Timestamp(date_from)
            if date_to:
                m &= t < pd.Timestamp(date_to) + pd.Timedelta("1D")
            freq = {"day": "D", "week": "W", "month": "MS"}.get(group_by, "D")
            g = w[m].groupby(t[m].dt.to_period(freq[0]).astype(str))[["n_events", "n_error", "n_fatal", "n_warn"]].sum()
            g = g.rename(columns={"n_events": "log_lines", "n_error": "error_lines", "n_fatal": "fatal_lines",
                                  "n_warn": "warning_lines"})
            g = g.astype(int)
            top = g.sort_values("error_lines", ascending=False).head(MAX_ROWS)
            return {"group_by": group_by, "periods": int(len(g)), "totals": g.sum().astype(int).to_dict(),
                    "top_periods_by_errors": top.to_dict("index")}
        if kind not in TABLES:
            return {"error": f"kind must be 'windows' or one of {list(TABLES)}"}
        df = self.table(dataset, kind)
        if df.empty:
            return {"total": 0}
        tcol = TABLES[kind][2]
        t = pd.to_datetime(df[tcol])
        m = pd.Series(True, index=df.index)
        if date_from:
            m &= t >= pd.Timestamp(date_from)
        if date_to:
            m &= t < pd.Timestamp(date_to) + pd.Timedelta("1D")
        df, t = df[m], t[m]
        if group_by in ("day", "week", "month"):
            key = t.dt.to_period({"day": "D", "week": "W", "month": "M"}[group_by]).astype(str)
        elif group_by in df:
            key = df[group_by].astype(str)
        else:
            return {"error": f"group_by must be day/week/month or a column of {kind}: "
                             f"{[c for c in df.columns if df[c].dtype == object][:15]}"}
        vc = key.value_counts()
        return {"kind": kind, "group_by": group_by, "total": int(len(df)), "groups": int(len(vc)),
                "counts": vc.head(MAX_ROWS).to_dict()}

    @lru_cache(maxsize=1)
    def _doc_sections(self) -> list[tuple[str, str, str]]:
        files = sorted((self.docs_root / "playbooks").glob("*.md")) + \
                [self.docs_root / n for n in ("README.md", "SCHEMA.md", "LOG_ANALYSIS_AGENT.md", "CORRELATION_AGENT.md",
                                              "PREDICTION_AGENT.md", "RECOMMENDATION_AGENT.md")]
        out = []
        for f in files:
            if not f.exists():
                continue
            title, buf = f.stem, []
            for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.startswith("#") and buf:
                    out.append((f.relative_to(self.docs_root).as_posix(), title, "\n".join(buf)))
                    buf = []
                if line.startswith("#"):
                    title = line.lstrip("# ").strip()
                buf.append(line)
            if buf:
                out.append((f.relative_to(self.docs_root).as_posix(), title, "\n".join(buf)))
        return out

    def docs(self, topic: str) -> dict:
        q = topic.lower().strip()
        gl = {k: v for k, v in GLOSSARY.items() if k in q or q in k}
        words = [w for w in re.findall(r"[a-z0-9_\-]+", q) if len(w) > 2]
        scored = []
        for path, title, body in self._doc_sections():
            low = (title + " " + body).lower()
            s = sum(low.count(w) for w in words) + 5 * sum(w in title.lower() for w in words)
            if s:
                scored.append((s, path, title, body))
        scored.sort(key=lambda x: -x[0])
        return {"glossary": gl,
                "sections": [{"file": p, "section": t, "text": _clip(b, 1800)} for _, p, t, b in scored[:3]]}


# ---------------------------------------------------------------- declarations for the LLM
DS = {"type": "string", "description": "Dataset id, e.g. 'bgl' or 'openstack'."}
DATE = {"type": "string", "description": "YYYY-MM-DD (data is from 2005-2006 for BGL)."}
DECLARATIONS = [
    {"name": "list_datasets", "description": "Datasets available and each agent's status and test summary.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "overview", "description": "Overall picture of one dataset: size, time span, log levels, services, "
                                        "labelled failures, each agent's headline numbers, results beating baseline.",
     "parameters": {"type": "object", "properties": {"dataset": DS}, "required": ["dataset"]}},
    {"name": "agent_report",
     "description": "Everything one agent's dashboard page shows: number tiles, tested results vs baselines with "
                    "verdicts, definition-of-done checks, every chart's data, and notes. Use for 'how good is X', "
                    "'what does this chart/number mean'.",
     "parameters": {"type": "object", "properties": {
         "dataset": DS,
         "agent": {"type": "string", "enum": AGENTS,
                   "description": "log_analysis (Agent 1, anomalies), correlation (Agent 2, root cause incidents), "
                                  "prediction (Agent 3, 30-min risk), recommendation (Agent 4, actions)."}},
         "required": ["dataset", "agent"]}},
    {"name": "search",
     "description": "Find rows: anomalies (Agent 1), incidents (Agent 2 root-cause groups), predictions (Agent 3 "
                    "Medium/High risk), recommendations (Agent 4), failures (labelled ground truth). Filters combine.",
     "parameters": {"type": "object", "properties": {
         "dataset": DS,
         "kind": {"type": "string", "enum": list(TABLES)},
         "severity": {"type": "string", "enum": ["High", "Medium", "Low"]},
         "confidence": {"type": "string", "enum": ["High", "Medium", "Low"]},
         "priority": {"type": "string", "enum": ["High", "Medium", "Low"]},
         "risk_level": {"type": "string", "enum": ["High", "Medium", "Low"]},
         "text": {"type": "string", "description": "Words that must all appear, e.g. a service (KERNEL), rack (R30), "
                                                   "host or category (memory)."},
         "date_from": DATE, "date_to": DATE,
         "sort": {"type": "string", "enum": ["newest", "oldest", "highest"]},
         "limit": {"type": "integer", "description": "Rows to return, max 25."}},
         "required": ["dataset", "kind"]}},
    {"name": "get_item",
     "description": "Full details of one anomaly (BGL-A00233), incident (BGL-C1262), recommendation (BGL-A00146-R1), "
                    "prediction High-risk episode (BGL-R0001) or labelled failure (BGL-GT-0397) by id, with related "
                    "items (its incident, its recommended actions) and evidence event_ids.",
     "parameters": {"type": "object", "properties": {"dataset": DS, "item_id": {"type": "string"}},
                    "required": ["dataset", "item_id"]}},
    {"name": "log_lines", "description": "The original log lines for event_ids (evidence).",
     "parameters": {"type": "object", "properties": {"dataset": DS, "event_ids": {"type": "array", "items": {"type": "string"}}},
                    "required": ["dataset", "event_ids"]}},
    {"name": "count",
     "description": "Counts per group. kind 'windows' = log, error, fatal and warning lines per day/week/month "
                    "(the busiest periods by errors). Other kinds count rows grouped by day/week/month or a column "
                    "such as severity, top_cause, category, signal, label_type, priority.",
     "parameters": {"type": "object", "properties": {
         "dataset": DS, "kind": {"type": "string", "enum": ["windows"] + list(TABLES)},
         "group_by": {"type": "string"}, "date_from": DATE, "date_to": DATE},
         "required": ["dataset", "kind", "group_by"]}},
    {"name": "docs",
     "description": "How LogPulse works: glossary (PR-AUC, lift, Isolation Forest, gate, definition of done ...) and "
                    "matching sections of the playbooks and agent docs.",
     "parameters": {"type": "object", "properties": {"topic": {"type": "string"}}, "required": ["topic"]}},
]


def call(store: Store, name: str, args: dict) -> dict:
    fn = getattr(store, name, None)
    if name not in {d["name"] for d in DECLARATIONS} or fn is None:
        return {"error": f"unknown tool {name}"}
    try:
        out = fn(**(args or {}))
    except TypeError as e:
        return {"error": f"bad arguments for {name}: {e}"}
    except Exception as e:  # noqa: BLE001  a tool error goes back to the model, not to the user
        return {"error": f"{type(e).__name__}: {e}"}
    s = json.dumps(out, default=str)
    if len(s) > 12000:
        return {"truncated": True, "data": s[:12000]}
    return json.loads(s)


# ---------------------------------------------------------------- citation check
ID_RX = re.compile(r"\b(?:BGL|OPENSTACK)-[A-Z0-9][A-Z0-9-]*\d\b|\b(?:bgl|openstack):[A-Za-z0-9_.\-]+:\d+\b")


def known_ids(store: Store, ds: str) -> set[str]:
    ids = set(store.events(ds)) | set(store.episodes(ds))
    for kind, (_, idcol, _, _) in TABLES.items():
        df = store.table(ds, kind)
        if idcol and not df.empty and idcol in df:
            ids |= set(df[idcol].astype(str))
    return ids


def check_citations(store: Store, ds: str, text: str) -> dict:
    cited = sorted(set(ID_RX.findall(text or "")))
    ok = known_ids(store, ds) if cited else set()
    return {"cited": cited, "unknown": [c for c in cited if c not in ok]}
