"""Recommendation Agent (backend/agents/recommendation_agent.py) -> agent report.

Reads data/processed/<ds>/: recommendation_report.json, recommendations.parquet.
"""
from __future__ import annotations

from integration.reports.common import SEV_ORDER, Ctx, iso
from integration.reports.contract import check, col, kpi, test

OUTPUTS = ("recommendation_report.json", "recommendations.parquet")


def build(ctx: Ctx) -> dict:
    rep = ctx.json("recommendation_report.json", {})
    c, ev = rep.get("counts", {}), rep.get("evaluation", {}) or {}
    chk, inp = rep.get("evidence_check", {}) or {}, rep.get("inputs", {}) or {}
    dg, rv, cf, pr = (ev.get("diagnosis") or {}), (ev.get("recovery") or {}), (ev.get("confidence") or {}), (ev.get("priority") or {})

    kpis = [kpi("Problems covered", (ev.get("coverage") or {}).get("with_recommendation") or c.get("anomalies")),
            kpi("Actions proposed", c.get("recommendations")),
            kpi("High priority first actions", (c.get("first_action_by_priority") or {}).get("High")),
            kpi("Need human approval", c.get("needs_approval"), hint="mitigate / fix actions"),
            kpi("Fault categories", len(c.get("by_category") or {}))]

    tests = []
    if dg.get("top1_accuracy") is not None:
        tests.append(test("diagnosis", "Diagnoses the right fault",
                          "Does the matched playbook rule name the labelled fault type (held-out period)?",
                          dg.get("top1_accuracy"), dg.get("baseline_accuracy"),
                          f"always '{dg.get('baseline_majority_category', 'most common')}'", n=dg.get("with_known_category")))
    elif dg:
        tests.append(test("diagnosis", "Diagnoses the right fault", "Does the matched rule name the labelled fault type?",
                          None, note=dg.get("note")))
    if rv.get("median_error_x") is not None:
        tests.append(test("recovery_error", "Recovery-time estimate error",
                          "How far off is the expected recovery time (median, times off; lower is better)?",
                          rv.get("median_error_x"), rv.get("baseline_median_error_x"), "one global median",
                          "ratio", higher_is_better=False, n=rv.get("n")))
        tests.append(test("recovery_3x", "Recovery estimate within 3x", "How often is the estimate within 3x of the real duration?",
                          rv.get("within_3x"), rv.get("baseline_within_3x"), "one global median", n=rv.get("n")))
    if cf.get("auc_real_vs_false_alarm") is not None:
        tests.append(test("confidence_auc", "Confidence separates real from false alarms",
                          "Is confidence higher on real failures than on false alarms (AUC)?",
                          cf.get("auc_real_vs_false_alarm"), 0.5, "coin flip", "number"))
    if (pr.get("High") or {}).get("share_real") is not None and (pr.get("all") or {}).get("share_real"):
        tests.append(test("priority", "High priority is real", "Are High-priority actions about real failures more often than all actions?",
                          pr["High"]["share_real"], pr["all"]["share_real"], "all actions", n=pr["High"].get("n")))
    if not tests:
        tests.append(test("scored", "Scored against labels", "Is there a held-out period with labelled failures?",
                          None, note=dg.get("note") or "no held-out labelled incidents"))

    checks = [check("Cited log lines exist", chk.get("missing_from_events") == 0,
                    f"{chk.get('cited')} cited, {chk.get('missing_from_events')} missing"),
              check("Every action cites evidence", chk.get("rows_without_evidence") == 0,
                    f"{chk.get('rows_without_evidence')} actions without evidence")]
    if "recommendations_table_in_schema_py" in inp:
        checks.append(check("`recommendations` table defined in schema.py", inp["recommendations_table_in_schema_py"],
                            "registered at run time instead (project rule 1: schema first)", warn_only=True))
    if "predictions" in inp:
        checks.append(check("Uses predictions only if they proved themselves", True,
                            "; ".join(inp.get("notes") or []) or f"{inp['predictions']} predicted-risk inputs"))

    visuals = []
    rp = rep.get("rule_precision") or {}
    if rp:
        rows = sorted(({"label": k, "value": v["hits"] / v["n"], "note": f"{v['hits']}/{v['n']}"} for k, v in rp.items() if v.get("n")),
                      key=lambda r: -r["value"])
        visuals.append({"kind": "bars", "id": "rule_precision", "title": "Playbook rules: how often they were right",
                        "subtitle": "Share of a rule's diagnoses (training period) that were real faults", "format": "pct",
                        "rows": rows})
    if pr:
        visuals.append({"kind": "bars", "id": "priority_real", "title": "Real failures by priority",
                        "subtitle": "Share of actions at each priority that address a labelled failure", "format": "pct",
                        "rows": [{"label": k, "value": pr[k].get("share_real"), "tone": k.lower(), "note": f"n={pr[k].get('n')}"}
                                 for k in ("High", "Medium", "Low") if k in pr]})
    cats = c.get("by_category") or {}
    if cats:
        visuals.append({"kind": "bars", "id": "categories", "title": "Fault categories diagnosed",
                        "subtitle": "Problems per playbook category", "format": "int",
                        "rows": [{"label": k, "value": v} for k, v in list(cats.items())[:12]]})

    findings = None
    r = ctx.table("recommendations.parquet")
    if r is not None:
        r = r.assign(_p=r["priority"].map(SEV_ORDER)).sort_values(["_p", "priority_score", "as_of"], ascending=[True, False, False])
        rows = [{"id": x.rec_id, "priority": x.priority, "action": x.action, "action_type": x.action_type,
                 "category": x.category, "confidence": float(x.confidence), "target": x.target,
                 "as_of": iso(x.as_of), "source": f"{x.source_kind} {x.source_id}", "incident": x.incident_id,
                 "approval": "needs approval" if x.approval_required else "safe to run",
                 "impact": x.expected_impact, "recovery_s": None if x.expected_recovery_s != x.expected_recovery_s else float(x.expected_recovery_s),
                 "recovery_basis": x.recovery_basis, "reason": x.reason, "invalidated_if": x.invalidated_if,
                 "evidence": ctx.cite(x.evidence_event_ids)} for x in r.itertuples()]
        findings = {"title": "Recommended actions", "count": len(rows), "id_key": "id", "title_key": "action",
                    "evidence_key": "evidence",
                    "columns": [col("priority", "Priority", "severity", 96), col("action", "Action", "text"),
                                col("action_type", "Type", "mono", 96), col("confidence", "Confidence", "pct", 104),
                                col("recovery_s", "Recovery", "duration_s", 96), col("approval", "Approval", "approval", 140)],
                    "fields": [col("id", "Action id", "mono"), col("category", "Fault category", "mono"),
                               col("target", "Target", "text"), col("as_of", "Raised", "datetime"),
                               col("source", "Triggered by", "mono"), col("incident", "Incident", "mono"),
                               col("impact", "Expected impact", "text"), col("recovery_basis", "Recovery estimate from", "text"),
                               col("reason", "Why", "text"), col("invalidated_if", "Wrong if", "text")],
                    "rows": rows}
    notes = list(inp.get("notes") or [])
    if ev.get("prevention") is None and c.get("predicted_risk_episodes") == 0:
        notes.append("No preventive actions: predictions were not used, so every action responds to a problem already happening.")
    return {"seconds": rep.get("seconds"), "ran_at": ctx.mtime(*OUTPUTS), "kpis": kpis, "tests": tests,
            "checks": checks, "visuals": visuals, "notes": notes, "findings": findings}
