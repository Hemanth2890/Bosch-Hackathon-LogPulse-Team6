"""Log Analysis Agent (Day 1, Milestone 2).

    python -m backend.agents.log_analysis_agent openstack
    python -m backend.agents.log_analysis_agent bgl

events -> windows (+ entities) -> statistical + Isolation Forest + novelty + duration
detectors -> false-alarm gate -> incidents with evidence -> severity (Low/Medium/High)
-> anomalies table -> ground truth + evaluation -> early signals + early warnings -> summary.
Writes schema tables to data/processed/<dataset>/: windows, entities, incidents, anomalies,
plus summary.json / summary.md / early_warnings.json. Anomalies that came before a labelled
incident carry f_early_warning_for (JSON list of incident ids) and f_lead_min. `run(state)` makes it usable as a LangGraph node.
"""
import json
import sys
import time

import pandas as pd

from backend.agents import insights
from backend.config import OUT, events_path, schema, settings
from backend.detection import duration_detector, early_signals, iforest_detector, statistical_detector
from backend.detection.playbook import definition_of_done
from backend.done import lines as done_lines, summary as done_summary
from backend.detection.incident_builder import entity_incidents, gate, novelty, to_anomalies, window_incidents
from backend.evaluation import evaluate, ground_truth
from backend.features.entity_features import build_entities
from backend.features.window_features import build_windows, load_events, prepare, template_matrix


class LogAnalysisAgent:
    name = "log_analysis"

    def analyze(self, dataset: str) -> dict:
        t0, s = time.time(), settings(dataset)
        window, out = s["window"], OUT / dataset
        out.mkdir(parents=True, exist_ok=True)
        ep = events_path(dataset)
        df = prepare(load_events(ep), window)

        windows = build_windows(df, dataset, window, s["top_scopes"], s.get("rack_scope", False))
        schema.write(windows, "windows", out / "windows.parquet")
        win = windows[windows["scope"] == "all"].reset_index(drop=True)
        idx = pd.DatetimeIndex(win["window_start"])

        cov = s.get("min_coverage", 0.5)
        w = pd.concat([win, statistical_detector.detect(win, s["history_windows"], s["z_threshold"], cov),
                       iforest_detector.detect(win, template_matrix(df, idx), s["iforest_trees"],
                                               s["iforest_max_samples"], s["iforest_contamination"], min_coverage=cov),
                       novelty(df, win)], axis=1)
        w["incident"] = gate(w)

        ents, hits = pd.DataFrame(), []
        if df["duration_s"].notna().any():
            ents = build_entities(df, dataset, "instance")
            schema.write(ents, "entities", out / "entities.parquet")
            hits = duration_detector.detect(ents, df, s["duration_z_threshold"])

        anomalies, incs = to_anomalies(window_incidents(df, w, window, s["incident_gap_windows"]) + entity_incidents(hits), dataset)

        gt = ground_truth.build(df, dataset, s["gt_gap"])
        if len(gt):
            schema.write(gt, "incidents", out / "incidents.parquet")
        lookback = pd.Timedelta(window) * s["lookback_windows"]
        horizon = pd.Timedelta(s.get("early_warning_horizon", "60min"))
        min_lead = float(s.get("min_lead_s", 60))
        warn = early_signals.early_warnings(incs, gt, window, horizon)
        if len(anomalies):
            by_id = {i["anomaly_id"]: i for i in incs}
            anomalies["f_early_warning_for"] = [json.dumps(by_id[a].get("early_warning_for", [])) for a in anomalies["anomaly_id"]]
            anomalies["f_lead_min"] = [by_id[a].get("lead_min") for a in anomalies["anomaly_id"]]
            anomalies["f_lead_min"] = anomalies["f_lead_min"].astype("float")
            schema.write(anomalies, "anomalies", out / "anomalies.parquet")
        (out / "early_warnings.json").write_text(json.dumps(warn, indent=2, default=str), encoding="utf-8")
        on, src = early_signals.onsets(df, gt, lookback)
        signals = {"onset_source": src, "onsets": int(len(on)), "lookback": str(lookback), "min_lead_s": min_lead,
                   "min_lift": s.get("min_lift", 2.0), "min_ratio": s.get("min_ratio", 1.5),
                   "template_precursors": early_signals.template_precursors(df, on, lookback, min_lead_s=min_lead,
                                                                            min_lift=s.get("min_lift", 2.0)),
                   "metric_precursors": early_signals.metric_precursors(w, on, window, s["lookback_windows"], bool(df["_lab"].any()),
                                                                        df, s.get("min_ratio", 1.5)),
                   "early_warnings": {"horizon": str(horizon),
                                      **early_signals.warning_summary(warn, len(gt), early_signals.chance_rate(incs, gt, w, window, horizon)),
                                      "examples": sorted(warn, key=lambda x: (x["type"] != "precursor", -x["lead_min"]))[:10]}}
        ev = evaluate.evaluate(df, w, incs, gt, ents, window, lookback)
        summary = insights.summarize(dataset, ep, df, w, incs, signals, ev, gt, out, window)
        summary["seconds"] = round(time.time() - t0, 1)
        dod = definition_of_done(summary, anomalies, df["event_id"], windows, cov)      # playbooks/log_analysis.md
        summary["definition_of_done"] = {"summary": done_summary(dod), "checks": dod}
        (out / "summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
        with open(out / "summary.md", "a", encoding="utf-8") as f:
            f.write("\n## Definition of done (playbooks/log_analysis.md)\n\n"
                    + "\n".join(f"- **{d['status']}** {d['check']}: {d['evidence']}" for d in dod) + "\n")
        return summary

    def run(self, state: dict) -> dict:
        """LangGraph node: {"dataset": ...} -> adds {"analysis": {dataset: summary paths + headline}}."""
        ds = state["dataset"]
        s = self.analyze(ds)
        return {"analysis": {ds: {"summary": str(OUT / ds / "summary.json"), "detection": s["detection"],
                                  "evaluation": s["evaluation"],
                                  "definition_of_done": s["definition_of_done"]["summary"]}}}


if __name__ == "__main__":
    for ds in sys.argv[1:] or ["openstack"]:
        r = LogAnalysisAgent().analyze(ds)
        print(f"\n== {ds} ({r['seconds']} s): {r['detection']}")
        for k in ("incident_level", "incident_level_high", "precision_by_severity", "entity_level", "window_level", "note"):
            if k in r["evaluation"]:
                print(f"  {k}: {r['evaluation'][k]}")
        print("  early signals:", [f"{m['metric']} {m['ratio']}x" for m in r["early_signals"]["metric_precursors"] if m["elevated"]][:4])
        ew = {k: v for k, v in r["early_signals"]["early_warnings"].items() if k != "examples"}
        print("  early warnings:", ew)
        print("  definition of done:", r["definition_of_done"]["summary"])
        print("\n".join(done_lines(r["definition_of_done"]["checks"])))
        print("  wrote:", OUT / ds)
