"""Correlation / Root-cause Agent (backend/agents/correlation_agent.py) -> agent report.

Reads data/processed/<ds>/: rca_report.json, rca.parquet, graphs/<rca_id>.json.
"""
from __future__ import annotations

import json

from integration.reports.common import SEV_ORDER, Ctx, as_list, as_obj, iso
from integration.reports.contract import check, col, kpi, test

OUTPUTS = ("rca_report.json", "rca.parquet")


def build(ctx: Ctx) -> dict:
    rep = ctx.json("rca_report.json", {})
    c, ev, chk = rep.get("counts", {}), rep.get("evaluation", {}) or {}, rep.get("evidence_check", {}) or {}
    svc, loc = ev.get("root_cause_service") or {}, ev.get("root_cause_location") or {}
    byc = ev.get("by_confidence") or {}

    kpis = [kpi("Anomalies in", c.get("anomalies")), kpi("Incidents out", c.get("incidents"),
                                                          hint="related anomalies grouped together"),
            kpi("High confidence", (c.get("by_confidence") or {}).get("High")),
            kpi("Anomalies per incident", ev.get("anomalies_per_incident"), "number"),
            kpi("Log lines cited", chk.get("cited_event_ids"))]

    tests = []
    if "coverage" in ev:
        tests.append(test("coverage", "Failures covered", "What share of labelled failures fall inside an incident?",
                          ev.get("coverage"), None))
    trivial = lambda ch: ch is not None and ch >= 0.999  # noqa: E731  only one candidate: nothing to judge

    def located(id_, what, hit, ch, n):
        """Hit rate vs picking at random. When chance is already >= 80%, a 1.25x lift is impossible
        (chance 0.9 -> at most 1.11x), so the misses are judged instead: same data, fair scale."""
        if hit is None:
            return test(id_, f"Root-cause {what}", f"Is the ranked root-cause {what} the failing one?", None)
        if ch is not None and 0.8 <= ch < 0.999:
            return test(id_, f"Root-cause {what} misses", f"How often is the ranked root-cause {what} NOT the failing one?",
                        round(1 - hit, 3), round(1 - ch, 3), f"random affected {what}", higher_is_better=False, n=n,
                        note=f"right {hit:.1%} of the time vs {ch:.1%} by picking a random affected {what}; "
                             "chance is high, so the misses show the difference")
        return test(id_, f"Root-cause {what}", f"Is the ranked root-cause {what} the failing one?", hit,
                    None if trivial(ch) else ch, f"random affected {what}", n=n,
                    note=f"only one affected {what} per failure, so chance is 100%" if trivial(ch) else None)

    if svc:
        tests.append(located("rc_service", "service", svc.get("hit_rate"), svc.get("chance"), svc.get("scored")))
    if loc:
        tests.append(located("rc_rack", "rack", loc.get("rack_hit_rate"), loc.get("rack_chance"), loc.get("scored")))
        tests.append(located("rc_host", "host", loc.get("host_hit_rate"), loc.get("host_chance"), loc.get("scored")))
    if "High" in byc and ev.get("precision") is not None:
        tests.append(test("confidence", "High confidence means real",
                          "Are High-confidence incidents real failures more often than incidents overall?",
                          byc["High"].get("precision"), ev.get("precision"), "all incidents",
                          n=byc["High"].get("incidents")))
    ent = ev.get("root_cause_entity") or {}
    if ent:
        tests.append(test("rc_entity", "Root-cause VM", "Is the root-cause entity the faulty VM?",
                          ent.get("hit_rate"), ent.get("chance"), "random affected VM", n=ent.get("scored")))

    checks = [check("Cited log lines exist", chk.get("missing_from_events") == 0,
                    f"{chk.get('cited_event_ids')} cited, {chk.get('missing_from_events')} missing")]
    inp = rep.get("inputs", {})
    if "rca_table_in_schema_py" in inp:
        checks.append(check("`rca` table defined in schema.py", inp["rca_table_in_schema_py"],
                            "registered at run time instead (project rule 1: schema first)", warn_only=True))
    if inp.get("events_coverage"):
        checks.append(check("Used the full events file", inp["events_coverage"] == "full",
                            f"events coverage: {inp['events_coverage']}", warn_only=True))

    visuals = []
    if byc:
        visuals.append({"kind": "bars", "id": "precision_by_confidence", "title": "Precision by confidence",
                        "subtitle": "Share of incidents at each confidence level that are real failures",
                        "format": "pct", "rows": [{"label": k, "value": byc[k].get("precision"), "tone": k.lower(),
                                                   "note": f"{byc[k].get('incidents')} incidents"}
                                                  for k in ("High", "Medium", "Low") if k in byc]})
    tops = c.get("top_causes") or {}
    if tops:
        visuals.append({"kind": "bars", "id": "top_causes", "title": "Most frequent root causes",
                        "subtitle": "Incidents per ranked root-cause component", "format": "int",
                        "rows": [{"label": k, "value": v} for k, v in list(tops.items())[:10]]})
    if loc or svc:
        rows = []
        if svc:
            rows.append({"label": "Service", "value": svc.get("hit_rate"), "baseline": svc.get("chance")})
        if loc:
            rows += [{"label": "Rack", "value": loc.get("rack_hit_rate"), "baseline": loc.get("rack_chance")},
                     {"label": "Host", "value": loc.get("host_hit_rate"), "baseline": loc.get("host_chance")}]
        visuals.append({"kind": "bars", "id": "rc_vs_chance", "title": "Root cause vs chance",
                        "subtitle": "Hit rate of the ranked root cause; the tick is a random affected one",
                        "format": "pct", "rows": rows})

    findings = None
    r = ctx.table("rca.parquet")
    if r is not None:
        r = r.assign(_s=r["severity"].map(SEV_ORDER), _c=r["confidence"].map(SEV_ORDER)) \
             .sort_values(["_s", "_c", "start"], ascending=[True, True, False])
        rows = []
        for x in r.itertuples():
            timeline = as_obj(x.timeline, [])
            for t in timeline:
                if t.get("event_id"):
                    ctx.cite([t["event_id"]])
            causes = as_obj(x.root_causes, [])
            for cz in causes:
                ctx.cite(cz.get("evidence_event_ids"))
            gid = None
            gp = ctx.path(f"graphs/{x.rca_id}.json")
            if gp.exists():
                ctx.graphs[x.rca_id] = json.loads(gp.read_text(encoding="utf-8"))
                gid = x.rca_id
            rows.append({
                "id": x.rca_id, "severity": x.severity, "confidence": x.confidence,
                "start": iso(x.start), "end": iso(x.end), "anomalies": int(x.n_anomalies),
                "anomaly_ids": as_list(x.anomaly_ids), "cause": x.top_cause, "where": x.top_cause_location,
                "score": float(x.top_score) if x.top_score == x.top_score else None,
                "evidence_strength": x.evidence_strength, "explanation": x.explanation,
                "services": as_obj(x.services, {}), "racks": as_obj(x.racks, {}),
                "suspected_dependencies": as_list(x.suspected_dependencies),
                "root_causes": [{"component": cz.get("component"), "score": cz.get("score"),
                                 "explanation": cz.get("explanation"), "factors": cz.get("factors")} for cz in causes],
                "timeline": timeline, "graph": gid, "evidence": ctx.cite(x.evidence_event_ids)})
        findings = {"title": "Incidents", "count": len(rows), "id_key": "id", "title_key": "explanation",
                    "evidence_key": "evidence", "graph_key": "graph", "timeline_key": "timeline",
                    "columns": [col("id", "Incident", "mono", 120), col("severity", "Severity", "severity", 96),
                                col("confidence", "Confidence", "level", 104), col("start", "Start", "datetime", 150),
                                col("cause", "Root cause", "mono", 120), col("where", "Where", "text", 170),
                                col("anomalies", "Anomalies", "int", 90)],
                    "fields": [col("explanation", "Explanation", "text"), col("score", "Cause score", "number"),
                               col("evidence_strength", "Evidence", "text"),
                               col("suspected_dependencies", "Also check", "tags"),
                               col("anomaly_ids", "Anomalies grouped", "tags"), col("root_causes", "Ranked causes", "causes")],
                    "rows": rows}

    notes = []
    if (svc and svc.get("hit_rate") is not None and svc.get("chance") is not None
            and not trivial(svc["chance"]) and svc["hit_rate"] <= svc["chance"]):
        notes.append("The root-cause service does not beat chance: nearly every failure involves the same service, "
                     "so naming it is no better than a guess. Rack-level location carries the signal.")
    return {"seconds": rep.get("seconds"), "ran_at": ctx.mtime(*OUTPUTS), "kpis": kpis, "tests": tests,
            "checks": checks, "visuals": visuals, "notes": notes, "findings": findings}
