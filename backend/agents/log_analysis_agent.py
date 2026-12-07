"""Log Analysis Agent (Day 1, Milestone 2).

    python -m backend.agents.log_analysis_agent openstack
    python -m backend.agents.log_analysis_agent bgl

events -> windows (+ entities) -> statistical + Isolation Forest + novelty + duration
detectors -> false-alarm gate -> incidents with evidence -> severity (Low/Medium/High)
-> anomalies table -> ground truth + evaluation -> early signals -> summary.
Writes schema tables to data/processed/<dataset>/: windows, entities, incidents, anomalies,
plus summary.json / summary.md. `run(state)` makes it usable as a LangGraph node.
"""
import sys
import time

import pandas as pd

from backend.agents import insights
from backend.config import OUT, events_path, schema, settings
from backend.detection import duration_detector, early_signals, iforest_detector, statistical_detector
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

        w = pd.concat([win, statistical_detector.detect(win, s["history_windows"], s["z_threshold"], s["z_std_threshold"]),
                       iforest_detector.detect(win, template_matrix(df, idx), s["iforest_trees"],
                                               s["iforest_max_samples"], s["iforest_contamination"]),
                       novelty(df, win)], axis=1)
        partial = w["f_coverage"] < 0.8          # first/last window of a log file: counts not comparable
        w.loc[partial, ["stat_flag", "stat_strong", "if_flag", "novelty_flag"]] = False
        w["incident"] = gate(w)
        score_cols = [c for c in w.columns if c.startswith(("mean_", "std_", "z_", "zr_"))]
        (w[["window_start", "n_events", "n_error", "n_fatal", "error_rate"] + score_cols
           + ["stat_score", "if_score", "votes", "flag", "incident"]]
         .assign(reasons=w["stat_reasons"].map("; ".join))
         .to_parquet(out / "window_scores.parquet", index=False))   # every window: mean, std, z, robust z

        ents, hits = pd.DataFrame(), []
        if df["duration_s"].notna().any():
            ents = build_entities(df, dataset, "instance")
            schema.write(ents, "entities", out / "entities.parquet")
            hits = duration_detector.detect(ents, df, s["duration_z_threshold"])

        anomalies, incs = to_anomalies(window_incidents(df, w, window, s["incident_gap_windows"]) + entity_incidents(hits), dataset)
        if len(anomalies):
            schema.write(anomalies, "anomalies", out / "anomalies.parquet")

        gt = ground_truth.build(df, dataset, s["gt_gap"])
        if len(gt):
            schema.write(gt, "incidents", out / "incidents.parquet")
        lookback = pd.Timedelta(window) * s["lookback_windows"]
        on, src = early_signals.onsets(df, gt, lookback)
        signals = {"onset_source": src, "onsets": int(len(on)), "lookback": str(lookback),
                   "template_precursors": early_signals.template_precursors(df, on, lookback),
                   "metric_precursors": early_signals.metric_precursors(w, on, window, s["lookback_windows"], bool(df["_lab"].any()), df)}
        ev = evaluate.evaluate(df, w, incs, gt, ents, window, lookback)
        summary = insights.summarize(dataset, ep, df, w, incs, signals, ev, gt, out, window)
        summary["seconds"] = round(time.time() - t0, 1)
        return summary

    def run(self, state: dict) -> dict:
        """LangGraph node: {"dataset": ...} -> adds {"analysis": {dataset: summary paths + headline}}."""
        ds = state["dataset"]
        s = self.analyze(ds)
        return {"analysis": {ds: {"summary": str(OUT / ds / "summary.json"), "detection": s["detection"],
                                  "evaluation": s["evaluation"]}}}


if __name__ == "__main__":
    for ds in sys.argv[1:] or ["openstack"]:
        r = LogAnalysisAgent().analyze(ds)
        print(f"\n== {ds} ({r['seconds']} s): {r['detection']}")
        for k in ("incident_level", "incident_level_high", "precision_by_severity", "entity_level", "window_level", "note"):
            if k in r["evaluation"]:
                print(f"  {k}: {r['evaluation'][k]}")
        print("  early signals:", [f"{m['metric']} {m['ratio']}x" for m in r["early_signals"]["metric_precursors"] if m["elevated"]][:4])
        print("  wrote:", OUT / ds)
