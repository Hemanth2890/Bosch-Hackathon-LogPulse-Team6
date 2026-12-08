"""Recommendation Agent (Day 2, Agent 4).

    python -m backend.agents.recommendation_agent openstack bgl

anomalies (Agent 1) + predicted risks (Agent 4) -> 1 read the log lines behind each one -> 2 diagnose the
fault with the playbook (backend/recommendation/playbook.py: message patterns, else the anomaly signal)
-> 3 pick the actions that fit (1-2 nodes -> that node, many -> shared cause, which VM start-up step was
slow) -> 4 score: confidence (how often this diagnosis was real before x share of fault lines it explains),
priority (urgency x confidence), expected recovery (median of past incidents of the same kind)
-> 5 add context: the RCA incident (Agent 2: root cause, location, dependencies) and any prediction.
Rule-based Python, no LLM. Every recommendation cites real event_ids.

Writes to data/processed/<dataset>/:
  recommendations.parquet      one row per action (table `recommendations`, see backend/recommendation/recommendation_table.py)
  recommendation_report.json   inputs used, counts, evidence check, evaluation on held-out time, top actions
  recommendation_summary.md    the same, readable
Labels are used only as past history (before each recommendation) and in the evaluation.
`run(state)` makes it a LangGraph node.
"""
import json
from pathlib import Path
import sys
import time

import pandas as pd

from backend.config import OUT, ROOT, schema
from backend.recommendation import playbook as pb
from backend.recommendation.evaluate import evaluate
from backend.recommendation.evidence import EventIndex, History, human
from backend.recommendation.inputs import (events_file, load_anomalies, load_ground_truth, load_predictions, load_rca,
                                           load_topology, settings)
from backend.done import lines as done_lines, summary as done_summary
from backend.recommendation.playbook import definition_of_done
from backend.recommendation.recommendation_table import RECOMMENDATION_COLUMNS, check, ensure_registered
from backend.recommendation.recommender import Recommender, anomaly_triggers, prediction_triggers, train_end

RANK = {"High": 0, "Medium": 1, "Low": 2}


def top_actions(rec: pd.DataFrame, k: int = 15) -> list[dict]:
    """Distinct (category, action, target), best first: 'drain node X (12 anomalies)', not 12 copies."""
    if rec.empty:
        return []
    out = []
    for _, g in rec.groupby(["category", "action", "target"], sort=False):
        b = g.loc[g["priority_score"].idxmax()]
        out.append({"rec_id": b["rec_id"], "priority": b["priority"], "priority_score": float(b["priority_score"]),
                    "category": b["category"], "action_type": b["action_type"], "action": b["action"],
                    "target": b["target"], "approval_required": bool(b["approval_required"]),
                    "confidence": float(b["confidence"]), "expected_recovery": human(b["expected_recovery_s"]),
                    "expected_impact": b["expected_impact"], "sources": int(g["source_id"].nunique()),
                    "first_seen": str(g["as_of"].min())[:19], "last_seen": str(g["as_of"].max())[:19],
                    "reason": b["reason"], "evidence_event_ids": json.loads(b["evidence_event_ids"])})
    return sorted(out, key=lambda r: (RANK[r["priority"]], -r["priority_score"], -r["sources"]))[:k]


class RecommendationAgent:
    name = "recommendation"

    def analyze(self, dataset: str, out_dir=None, events=None, prior_precision: dict | None = None) -> dict:
        """prior_precision: rule precision learned earlier (a live replay passes the full run's), used instead
        of learning it from this run's own early anomalies."""
        t0, s = time.time(), settings(dataset)
        problems = pb.check()
        if problems:
            raise ValueError("playbook problems: " + "; ".join(problems))
        out = out_dir or OUT / dataset
        out.mkdir(parents=True, exist_ok=True)
        anoms, a_path = load_anomalies(dataset, out)
        e_path, coverage = (events, "given") if events else events_file(dataset)
        incidents = load_ground_truth(dataset, out)
        preds, pred_note = load_predictions(dataset, out, s["use_predictions"], s["prediction_min_lift"])
        if preds is not None:                 # playbook: act on High risk only; Medium is watch-only (no better than chance)
            levels = ["High"] if s.get("prediction_min_level", "High") == "High" else ["Medium", "High"]
            preds = preds[preds["risk_level"].isin(levels)]
            pred_note += f"; acting on {' and '.join(levels)} risk only"
        rca, notes = load_rca(dataset, out)
        notes = [pred_note] + notes
        ix = EventIndex.load(dataset, e_path)
        cut = train_end(ix, s["train_fraction"])

        # 1-5 for every anomaly and every predicted-risk episode
        rcm = Recommender(ix, dataset, History(incidents, dataset, s["min_history"]), preds,
                          load_topology(s.get("topology")), s)
        triggers = anomaly_triggers(anoms, rca) + prediction_triggers(preds, dataset, s["prediction_lookback"])
        if prior_precision is not None:
            rcm.precision = prior_precision
        else:
            rcm.learn(triggers, incidents, cut)              # precision of each diagnosis, before `cut` only
        rows, skipped = [], []
        for t in triggers:
            r = rcm.recommend(t)
            rows += r
            if not r:
                skipped.append(t.id)
        rec = pd.DataFrame(rows, columns=[n for n, _, _ in RECOMMENDATION_COLUMNS])

        in_schema = ensure_registered()
        problems = check(rec)
        if problems:
            raise ValueError("recommendations failed checks: " + "; ".join(problems))
        schema.write(rec, "recommendations", out / "recommendations.parquet")

        ev_report = evaluate(rec, anoms, incidents, ix, dataset, cut)   # labels used only here
        first = rec[rec["rank"] == 1]
        report = {
            "dataset": dataset, "seconds": round(time.time() - t0, 1),
            "inputs": {"anomalies": _rel(a_path), "events": getattr(e_path, "name", str(e_path)),
                       "events_coverage": coverage, "topology": s.get("topology"),
                       "ground_truth_incidents": 0 if incidents is None else len(incidents),
                       "predictions": 0 if preds is None else len(preds), "rca_linked_anomalies": len(rca),
                       "recommendations_table_in_schema_py": in_schema, "notes": notes},
            "settings": {k: v for k, v in s.items() if k != "topology"},
            "counts": {"anomalies": len(anoms), "predicted_risk_episodes": sum(t.kind == "prediction" for t in triggers),
                       "recommendations": len(rec), "sources_without_evidence": skipped,
                       "first_action_by_priority": first["priority"].value_counts().to_dict(),
                       "by_category": first["category"].value_counts().to_dict(),
                       "needs_approval": int(rec["approval_required"].sum()),
                       "linked_to_rca_incident": int(first["incident_id"].notna().sum())},
            "split": {"train_end": str(cut), "note": "diagnosis precision learned before train_end; "
                      "recovery history is past-only per recommendation"},
            "rule_precision": rcm.precision,
            "evidence_check": ev_report.pop("evidence"),
            "evaluation": ev_report,
            "top_actions": top_actions(rec),
        }
        dod = definition_of_done(report, rec)                              # playbooks/recommendation.md
        report["definition_of_done"] = {"summary": done_summary(dod), "checks": dod}
        (out / "recommendation_report.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
        (out / "recommendation_summary.md").write_text(_markdown(report), encoding="utf-8")
        return report

    def run(self, state: dict) -> dict:
        """LangGraph node: {"dataset": ...} -> {"recommendation": {dataset: paths + headline numbers}}."""
        ds = state["dataset"]
        try:
            r = self.analyze(ds)
        except Exception as e:  # the graph keeps going; the error is reported in the state
            return {"errors": list(state.get("errors", [])) + [f"recommendation[{ds}]: {type(e).__name__}: {e}"]}
        return {"recommendation": {**state.get("recommendation", {}), ds: {
            "recommendations": str(OUT / ds / "recommendations.parquet"),
            "report": str(OUT / ds / "recommendation_report.json"), "counts": r["counts"],
            "evaluation": r["evaluation"], "top_actions": r["top_actions"][:5],
            "definition_of_done": r["definition_of_done"]["summary"]}}}


def _rel(p) -> str:
    """Path relative to the repo, so reports never carry a local user folder."""
    try:
        return str(Path(p).resolve().relative_to(ROOT.resolve()))
    except ValueError:
        return Path(p).name


def _markdown(r: dict) -> str:
    c, e = r["counts"], r["evaluation"]
    lines = [f"# Recommendations: {r['dataset']}", "",
             f"{c['anomalies']} anomalies and {c['predicted_risk_episodes']} predicted-risk episodes -> "
             f"**{c['recommendations']} actions** (first action per source: {c['first_action_by_priority']}). "
             f"{c['needs_approval']} change the system and need approval. {c['linked_to_rca_incident']} anomalies "
             f"are linked to an RCA incident. Events: `{r['inputs']['events']}` ({r['inputs']['events_coverage']}).", "",
             "## Evaluation (held-out last part of time; labels used only here)", ""]
    d = e.get("diagnosis", {})
    if "top1_accuracy" in d:
        lines += [f"- Fault category right: **{d['top1_accuracy']:.0%}** of {d['with_known_category']} anomalies on real "
                  f"incidents (baseline, always `{d['baseline_majority_category']}`: {d['baseline_accuracy']:.0%})"]
    else:
        lines += [f"- Diagnosis: {d.get('note')}"]
    if e.get("recovery"):
        rv = e["recovery"]
        lines += [f"- Recovery estimate off by ~{rv['median_error_x']}x (baseline {rv['baseline_median_error_x']}x); "
                  f"within 3x: {rv['within_3x']:.0%} (baseline {rv['baseline_within_3x']:.0%})"]
    cf = e.get("confidence", {})
    if cf.get("auc_real_vs_false_alarm") is not None:
        lines += [f"- Confidence separates real incidents from false alarms: AUC {cf['auc_real_vs_false_alarm']} (0.5 = chance)"]
    pr = e.get("priority", {})
    if pr:
        lines += ["- Share of first actions on real incidents: " + ", ".join(
            f"{k} {v['share_real']:.0%} (n={v['n']})" for k, v in pr.items() if v.get("share_real") is not None)]
    ec = r["evidence_check"]
    lines += [f"- Evidence: {ec['cited']} event_ids cited, {ec['missing_from_events']} missing from the events", "",
              "## Definition of done (playbooks/recommendation.md)", ""]
    lines += [f"- **{d['status']}** {d['check']}: {d['evidence']}" for d in r.get("definition_of_done", {}).get("checks", [])]
    lines += ["", "## Top actions", ""]
    for a in r["top_actions"][:10]:
        lines += [f"- **[{a['priority']}]** {a['action']} (target `{a['target']}`, confidence {a['confidence']:.2f}, "
                  f"recovery ~{a['expected_recovery']}, {a['sources']} source(s))"
                  + (" *needs approval*" if a["approval_required"] else ""),
                  f"  - why: {a['reason']}", f"  - evidence: {', '.join(a['evidence_event_ids'][:3])}"]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    for ds in sys.argv[1:] or ["openstack"]:
        r = RecommendationAgent().analyze(ds)
        c = r["counts"]
        print(f"\n== {ds} ({r['seconds']} s, events: {r['inputs']['events_coverage']})")
        print(f"  counts: anomalies {c['anomalies']}, predicted-risk episodes {c['predicted_risk_episodes']}, "
              f"recommendations {c['recommendations']}, first action {c['first_action_by_priority']}, "
              f"linked to RCA {c['linked_to_rca_incident']}")
        print(f"  evidence check: {r['evidence_check']}")
        for k, v in r["evaluation"].items():
            print(f"  {k}: {v}")
        print("  definition of done:", r["definition_of_done"]["summary"])
        print(chr(10).join(done_lines(r["definition_of_done"]["checks"])))
        for a in r["top_actions"][:3]:
            print(f"  [{a['priority']} {a['priority_score']:.2f} conf {a['confidence']:.2f}] {a['action']}  "
                  f"(recovery ~{a['expected_recovery']}, {a['sources']} source(s))")
        print(f"  wrote: {OUT / ds}")
