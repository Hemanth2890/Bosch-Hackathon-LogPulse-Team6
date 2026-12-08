"""Correlation / Root-cause Agent (Day 2, Agent 2).

    python -m backend.agents.correlation_agent bgl openstack

anomalies (Agent 1) -> 1 group related anomalies into incidents (time + shared service / rack /
host / VM / topology dependency) -> 2 enrich with the topology (role, layer, dependencies)
-> 3 timeline (first abnormal line per service and rack) -> 4 rank root-cause candidates
(earliest, upstream, severity, impact), each with evidence event_ids -> 5 evidence graph JSON.

Writes to data/processed/<dataset>/:
  rca.parquet        one row per incident (table `rca`, see backend/correlation/rca_table.py)
  graphs/<id>.json   evidence graph per incident (nodes + edges)
  rca_report.json    inputs used, counts, evaluation against labels, top incidents
  rca_summary.md     the same, readable
Labels are used only in the evaluation. `run(state)` makes it a LangGraph node.
"""
import json
import sys
import time

import pandas as pd

from backend.config import OUT, ROOT, schema
from backend.correlation import evidence_graph, grouping, root_cause
from backend.correlation.evaluate import evaluate
from backend.correlation.history import History
from backend.correlation.inputs import (correlation_settings, load_anomalies, load_entities, load_events,
                                        load_ground_truth, rows_by_id)
from backend.correlation.playbook import definition_of_done
from backend.correlation.rca_table import ensure_registered
from backend.done import lines as done_lines, summary as done_summary
from backend.correlation.topology import Topology

RANK = {"High": 0, "Medium": 1, "Low": 2}


class CorrelationAgent:
    name = "correlation"

    def analyze(self, dataset: str, history_seed: list[dict] | None = None) -> dict:
        """history_seed: earlier incidents ({start, end, root_causes}) to count as history before this run's
        first incident. A live replay passes the full run's incidents from before its slice (all in the past)."""
        t0, s = time.time(), correlation_settings(dataset)
        out = OUT / dataset
        (out / "graphs").mkdir(parents=True, exist_ok=True)
        for old in (out / "graphs").glob("*.json"):
            old.unlink()
        topo = Topology(s.get("topology"))
        anoms, a_path = load_anomalies(dataset)
        ev, e_path, coverage = load_events(dataset)
        gt, ents = load_ground_truth(dataset), load_entities(dataset)

        # 1. group
        fps = [grouping.footprint(a, ev, coverage, s["abnormal_min_severity"]) for _, a in anoms.iterrows()]
        groups = grouping.group(anoms, fps, s["group_gap"], topo, s["require_shared_context"])

        # 2-4. enrich, timeline, root causes
        # in start order, so `history` only ever sees failures confirmed before each incident (history.py)
        hist, incs = History(gt, s), []
        for old in sorted(history_seed or [], key=lambda i: i["start"]):
            hist.add(old)
        for g in sorted(groups, key=lambda g: anoms.iloc[g]["start"].min()):
            cl = anoms.iloc[g]
            inc = root_cause.build(cl, ev, coverage, topo, s, ents, hist.prior(cl["start"].min()))
            hist.add(inc)
            incs.append(inc)
        incs.sort(key=lambda i: i["start"])
        rows = []
        for n, inc in enumerate(incs, 1):
            rid = f"{dataset.upper()}-C{n:04d}"
            inc["rca_id"] = rid
            top = inc["root_causes"][0] if inc["root_causes"] else None
            loc = top["location"] if top else {}
            # 5. evidence graph
            graph = evidence_graph.build(rid, inc, topo)
            gpath = out / "graphs" / f"{rid}.json"
            gpath.write_text(json.dumps(graph, indent=1, default=str), encoding="utf-8")
            rows.append({"rca_id": rid, "dataset": dataset, "start": inc["start"], "end": inc["end"],
                         "n_anomalies": len(inc["anomaly_ids"]), "anomaly_ids": json.dumps(inc["anomaly_ids"]),
                         "severity": inc["severity"], "services": json.dumps(inc["services"]),
                         "hosts": json.dumps(inc["hosts"]), "racks": json.dumps(inc["racks"]),
                         "entity_ids": json.dumps(inc["entity_ids"]),
                         "timeline": json.dumps(inc["timeline"], default=str),
                         "root_causes": json.dumps(inc["root_causes"], default=str),
                         "top_cause": top["component"] if top else "",
                         "top_cause_location": f"{loc['kind']} {loc['value']}".strip() if loc else None,
                         "top_score": float(top["score"]) if top else 0.0, "confidence": inc["confidence"],
                         "evidence_strength": inc["evidence_strength"],
                         "suspected_dependencies": json.dumps(inc["suspected_dependencies"]),
                         "evidence_event_ids": json.dumps(inc["evidence_event_ids"]),
                         "explanation": inc["explanation"][:400],
                         "graph_path": str(gpath.relative_to(ROOT)).replace("\\", "/")})
        rca = pd.DataFrame(rows)

        # evaluation (labels used only here)
        ev_report, matches = evaluate(rca, incs, gt, s["gt_tolerance"])
        if len(rca):
            rca["f_gt_incident_ids"] = [json.dumps(m) for m in matches]

        in_schema = ensure_registered()
        if len(rca):
            schema.write(rca, "rca", out / "rca.parquet")
        cited = {i for inc in incs for c in inc["root_causes"] for i in c["evidence_event_ids"]}
        found = set(rows_by_id(ev, cited)["event_id"].astype(str))
        missing = sorted(cited - found)
        report = {
            "dataset": dataset, "seconds": round(time.time() - t0, 1),
            "inputs": {"anomalies": str(a_path.relative_to(ROOT)), "events": str(e_path.name),
                       "events_coverage": coverage, "topology": s.get("topology"),
                       "ground_truth_incidents": int(len(gt)), "rca_table_in_schema_py": in_schema},
            "settings": {k: v for k, v in s.items() if k != "topology"},
            "counts": {"anomalies": int(len(anoms)), "incidents": int(len(rca)),
                       "by_severity": rca["severity"].value_counts().to_dict() if len(rca) else {},
                       "by_confidence": rca["confidence"].value_counts().to_dict() if len(rca) else {},
                       "by_evidence_strength": rca["evidence_strength"].value_counts().to_dict() if len(rca) else {},
                       "top_causes": rca["top_cause"].value_counts().head(10).to_dict() if len(rca) else {}},
            "evidence_check": {"cited_event_ids": len(cited), "missing_from_events": len(missing),
                               "examples_missing": missing[:5]},
            "evaluation": ev_report,
            "top_incidents": [_brief(i) for i in sorted(incs, key=lambda i: (RANK.get(i["severity"], 9), RANK.get(i["confidence"], 9),
                                                                            -len(i["anomaly_ids"]), -i["n_abnormal_lines"]))[:10]],
        }
        dod = definition_of_done(report, rca, anoms)                   # playbooks/correlation.md
        report["definition_of_done"] = {"summary": done_summary(dod), "checks": dod}
        (out / "rca_report.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
        (out / "rca_summary.md").write_text(_markdown(report), encoding="utf-8")
        return report

    def run(self, state: dict) -> dict:
        """LangGraph node: {"dataset": ...} -> {"correlation": {dataset: paths + headline numbers}}."""
        ds = state["dataset"]
        try:
            r = self.analyze(ds)
        except Exception as e:  # the graph keeps going; the error is reported in the state
            return {"errors": list(state.get("errors", [])) + [f"correlation[{ds}]: {type(e).__name__}: {e}"]}
        return {"correlation": {**state.get("correlation", {}), ds: {
            "rca": str(OUT / ds / "rca.parquet"), "graphs": str(OUT / ds / "graphs"),
            "report": str(OUT / ds / "rca_report.json"), "counts": r["counts"], "evaluation": r["evaluation"],
            "definition_of_done": r["definition_of_done"]["summary"],
            "top_incidents": r["top_incidents"][:3]}}}


def _brief(i: dict) -> dict:
    top = i["root_causes"][0] if i["root_causes"] else {}
    return {"rca_id": i["rca_id"], "start": str(i["start"]), "end": str(i["end"]), "severity": i["severity"],
            "anomalies": len(i["anomaly_ids"]), "confidence": i["confidence"], "evidence_strength": i["evidence_strength"],
            "explanation": i["explanation"],
            "top_cause": top.get("explanation", ""), "evidence_event_ids": top.get("evidence_event_ids", [])}


def _markdown(r: dict) -> str:
    c, e = r["counts"], r["evaluation"]
    lines = [f"# Correlation / root cause: {r['dataset']}", "",
             f"{c['anomalies']} anomalies from the Log Analysis Agent grouped into **{c['incidents']} incidents** "
             f"({e.get('anomalies_per_incident')} anomalies per incident). Events: `{r['inputs']['events']}` "
             f"({r['inputs']['events_coverage']}).", "",
             f"- Severity: {c['by_severity']}", f"- Confidence of the top cause: {c['by_confidence']}",
             f"- Evidence strength: {c['by_evidence_strength']} (statistical = no warning or error lines; always Low confidence)",
             f"- Most frequent top causes: {c['top_causes']}",
             f"- Evidence check: {r['evidence_check']['cited_event_ids']} cited event_ids, "
             f"{r['evidence_check']['missing_from_events']} missing from the events file", "",
             "## Against the labels (evaluation only)", ""]
    dod = r.get("definition_of_done", {}).get("checks", [])
    for k in ("coverage", "precision", "precision_by_severity", "by_confidence", "root_cause_service",
              "root_cause_location", "root_cause_entity", "note"):
        if k in e:
            lines.append(f"- **{k}**: {e[k]}")
    lines += ["", "## Definition of done (playbooks/correlation.md)", ""] + [
        f"- **{d['status']}** {d['check']}: {d['evidence']}" for d in dod]
    lines += ["", "## Top incidents", ""]
    for i in r["top_incidents"]:
        lines += [f"### {i['rca_id']} ({i['severity']}, confidence {i['confidence']}, evidence: {i['evidence_strength']})",
                  f"{i['start']} to {i['end']}, {i['anomalies']} anomal{'y' if i['anomalies'] == 1 else 'ies'}", "",
                  i["explanation"], "",
                  f"- Top cause: {i['top_cause']}", f"- Evidence: {', '.join(i['evidence_event_ids'])}", ""]
    return "\n".join(lines)


if __name__ == "__main__":
    for ds in sys.argv[1:] or ["openstack"]:
        r = CorrelationAgent().analyze(ds)
        print(f"\n== {ds} ({r['seconds']} s, events: {r['inputs']['events_coverage']})")
        print("  counts:", r["counts"])
        print("  evidence check:", r["evidence_check"])
        for k in ("coverage", "precision", "by_confidence", "root_cause_service", "root_cause_location", "root_cause_entity"):
            if k in r["evaluation"]:
                print(f"  {k}: {r['evaluation'][k]}")
        print("  definition of done:", r["definition_of_done"]["summary"])
        print("\n".join(done_lines(r["definition_of_done"]["checks"])))
        for i in r["top_incidents"][:3]:
            print(f"  {i['rca_id']} [{i['severity']}/{i['confidence']}] {i['explanation']}")
        print("  wrote:", OUT / ds)
