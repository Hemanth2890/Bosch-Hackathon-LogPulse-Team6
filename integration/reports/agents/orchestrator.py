"""Orchestrator (backend/orchestration/orchestrator.py) -> agent report.

Reads data/processed/<ds>/orchestrator_run.json, the audit trail of the latest run. The `reports` step is
the step that builds this page, so it shows as running here; its result is in the next run's history line.
"""
from __future__ import annotations

from integration.reports.common import Ctx
from integration.reports.contract import check, col, kpi

OUTPUTS = ("orchestrator_run.json",)
TONE = {"ok": "low", "reused": "low", "skipped": "medium", "failed": "high"}


def build(ctx: Ctx) -> dict:
    r = ctx.json("orchestrator_run.json", {})
    steps = [s for s in r.get("steps", []) if s.get("status")]
    n = lambda st: sum(s["status"] == st for s in steps)  # noqa: E731
    agents = [s for s in steps if s["id"] not in ("publish", "reports")]
    retries = sum(max(0, s.get("attempts", 0) - 1) for s in steps)

    kpis = [kpi("Agents succeeded", f"{sum(s['status'] in ('ok', 'reused') for s in agents)} of {len(agents)}", "text"),
            kpi("Steps failed", n("failed")),
            kpi("Steps skipped", n("skipped"), hint="upstream did not succeed, so not run on stale files"),
            kpi("Retries", retries, hint="transient errors only"),
            kpi("Run time", sum(s.get("seconds") or 0 for s in steps), "seconds"),
            kpi("Engine", r.get("engine") or "unknown", "text")]

    checks = []
    for s in steps:
        dod = s.get("definition_of_done") or {}
        detail = "; ".join(s.get("problems") or []) or (s["errors"][-1]["error"] if s.get("errors") else "") \
            or s.get("note") or (f"outputs fresh and valid; {sum((s.get('rows') or {}).values()):,} rows" if s.get("rows") else "done")
        if dod:
            detail += f"; definition of done {dod.get('Pass', 0)} pass / {dod.get('Fail', 0)} fail / {dod.get('Unverified', 0)} unverified"
        if s.get("recovery"):
            detail += f"; {s['recovery']}"
        status_ok = None if s["status"] == "skipped" else s["status"] in ("ok", "reused")
        checks.append(check(f"{s['name']}: {s['status']}", status_ok, detail))

    visuals = [{"kind": "bars", "id": "step_seconds", "title": "Time per step",
                "subtitle": f"Run {r.get('run_id', '')}", "format": "seconds",
                "rows": [{"label": s["name"], "value": s.get("seconds"), "tone": TONE.get(s["status"]),
                          "note": s["status"] + (f", {s['attempts']} attempts" if s.get("attempts", 0) > 1 else "")}
                         for s in steps]}]

    rows = [{"id": s["id"], "name": s["name"], "status": s["status"], "attempts": s.get("attempts"),
             "seconds": s.get("seconds"), "needs": s.get("needs") or [], "started": s.get("started_at"),
             "finished": s.get("finished_at"), "recovery": s.get("recovery") or "",
             "problems": "; ".join(s.get("problems") or []) or "none",
             "warnings": "; ".join(s.get("warnings") or []) or "none",
             "note": s.get("note") or "", "evidence": []} for s in steps]
    findings = {"title": "Pipeline steps", "count": len(rows), "id_key": "id", "title_key": "name",
                "evidence_key": "evidence",
                "columns": [col("name", "Step", "text"), col("status", "Status", "mono", 96),
                            col("attempts", "Attempts", "int", 88), col("seconds", "Time", "duration_s", 96)],
                "fields": [col("id", "Step id", "mono"), col("needs", "Needs", "tags"), col("started", "Started", "datetime"),
                           col("finished", "Finished", "datetime"), col("recovery", "Recovery", "text"),
                           col("problems", "Contract problems", "text"), col("warnings", "Warnings", "text"),
                           col("note", "Note", "text")],
                "rows": rows}

    notes = [f"Run {r.get('run_id')}: {r.get('status')}" + (f", started from {r['from_step']}" if r.get("from_step") else "") + "."]
    notes += [f"{s['name']}: {w}" for s in steps for w in s.get("warnings") or []]
    if not r.get("publish", True):
        notes.append("Run with --no-publish: the dashboard files were not refreshed by this run.")
    return {"seconds": r.get("seconds"), "ran_at": r.get("finished_at") or r.get("started_at"), "kpis": kpis,
            "tests": [], "checks": checks, "visuals": visuals, "notes": notes, "findings": findings}
