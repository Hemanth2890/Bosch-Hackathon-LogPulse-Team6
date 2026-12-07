"""The Day 1 agents. Each agent owns one job, reads/writes files in data/processed, and
returns a small JSON-able result, so LangGraph can checkpoint the state between steps.

    IngestionAgent    raw logs -> shared schema (+ Drain3 templates, gold/silver labels)
    SeverityAgent     cross-system event-severity classifier (INFO/WARN/ERROR/CRITICAL)
    LogAnalysisAgent  metrics, anomaly detection, incidents (SEV1-4), early signals, evaluation
    InsightAgent      plain-language findings + reports + Day 2 hand-off

No agent uses an LLM to *detect* anything: detection and classification are ML/statistics
and fully reproducible. The InsightAgent may optionally use a local LLM to rephrase facts
it was given; if the LLM is unavailable the deterministic text is used.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from .detectors import detect, line_scores
from .evaluate import evaluate
from .explore import explore
from .incidents import build_incidents
from .ingest import ingest, save_parquet
from .metrics import choose_window, compute_metrics, template_matrix
from .registry import PROJECT_ROOT, get_profile
from .severity import (SEV_CLASSES, SeverityModel, apply_model, build_table, evaluate_model,
                       native_baseline_bgl, rule_floor)
from .signals import entity_hotspots, failure_onsets, metric_precursors, template_precursors

PROCESSED = PROJECT_ROOT / "data" / "processed"
MODELS = PROJECT_ROOT / "models"
REPORTS = PROJECT_ROOT / "reports"


def _jsonable(o):
    if isinstance(o, dict):
        return {str(k): _jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_jsonable(v) for v in o]
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return None if np.isnan(o) else float(o)
    if isinstance(o, (pd.Timestamp, pd.Timedelta)):
        return str(o)
    if isinstance(o, float) and np.isnan(o):
        return None
    return o


def write_json(obj, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_jsonable(obj), indent=2, default=str), encoding="utf-8")


def read_json(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def logs_path(system: str) -> Path:
    return PROCESSED / system / "logs.parquet"


# ============================================================================ agents
class IngestionAgent:
    name = "ingestion"

    def run(self, system: str, source: str = "auto", max_lines: int | None = None) -> dict:
        t = time.time()
        profile = get_profile(system)
        df, stats = ingest(profile, source=source, max_lines=max_lines)
        save_parquet(df, logs_path(system))
        st = stats.as_dict()
        write_json(st, PROCESSED / system / "ingest_stats.json")
        return {"system": system, "path": str(logs_path(system)), "stats": st,
                "lines": len(df), "templates": int(df["template_id"].nunique()),
                "seconds": round(time.time() - t, 2)}


class SeverityAgent:
    name = "severity"
    model_path = MODELS / "severity.joblib"

    def run(self, systems: list[str]) -> dict:
        t = time.time()
        frames = {s: pd.read_parquet(logs_path(s)) for s in systems}
        tab = build_table(frames)
        metrics, oof = evaluate_model(tab)
        bl = native_baseline_bgl(frames["bgl"]) if "bgl" in frames else None
        if bl:
            metrics["bgl_native_fatal_baseline"] = bl
        model = SeverityModel.fit(tab)
        model.save(self.model_path)
        dist = {}
        for s, df in frames.items():
            rules = get_profile(s).get("severity_rules")
            df = apply_model(model, df, rules)
            # out-of-fold severity (model never saw this template): used ONLY for evaluation
            key = pd.DataFrame({"component": df["component"].astype(str), "template_id": df["template_id"]})
            o = (oof[oof["system"] == s].drop(columns=["system", "target"])
                 .drop_duplicates(["component", "template_id"]))
            m = key.merge(o, on=["component", "template_id"], how="left")
            floor = np.clip(rule_floor(df, rules), 0, 3) / 3
            df["sev_oof_expected"] = np.maximum(m["oof_expected"].fillna(0).to_numpy(), floor).astype("float32")
            df.to_parquet(PROCESSED / s / "logs_scored.parquet", index=False)
            dist[s] = df["sev_class"].value_counts().reindex(SEV_CLASSES, fill_value=0).to_dict()
            if (df["label_source"] == "gold").any():
                gold = df["label"] == 1
                metrics.setdefault("in_sample_gold", {})[s] = {
                    "alerts_classified_critical": int((gold & (df["sev_pred"] == 3)).sum()),
                    "alerts": int(gold.sum()),
                    "fatal_normal_downgraded": int((~gold & df["native_level"].isin(["FATAL", "FAILURE"])
                                                    & (df["sev_pred"] < 3)).sum()),
                }
        metrics["training_rows"] = {"templates": int((tab["source"] != "seed").sum()),
                                    "seed_examples": int((tab["source"] == "seed").sum()),
                                    "by_source": tab.groupby("source")["count"].sum().to_dict()}
        metrics["predicted_distribution"] = dist
        write_json(metrics, PROCESSED / "severity_eval.json")
        return {"model": str(self.model_path), "metrics": metrics, "seconds": round(time.time() - t, 2)}

    def classify(self, message: str, component: str = "") -> dict:
        """Classify one free-text message (used by the dashboard / Day 2 advisor)."""
        model = SeverityModel.load(self.model_path)
        return model.explain(f"{component} {message}".strip())


class LogAnalysisAgent:
    name = "log_analysis"

    def run(self, system: str) -> dict:
        t = time.time()
        profile = get_profile(system)
        df = pd.read_parquet(PROCESSED / system / "logs_scored.parquet")
        cfg = {k: profile.setting(k) for k in ["window", "target_windows", "zscore_threshold", "history_windows",
                                                "iforest_contamination", "lookback_windows", "incident_gap_windows"]}
        window = cfg["window"] if cfg["window"] != "auto" else choose_window(df["timestamp"], cfg["target_windows"])

        metrics = compute_metrics(df, window)
        tmat = template_matrix(df, window)
        wins = detect(df, metrics, tmat, window, cfg)
        lscore = line_scores(df.assign(severity=(df["sev_expected"] * 3)))
        incidents = build_incidents(df, wins, window, lscore, cfg["incident_gap_windows"])
        lookback = pd.Timedelta(window) * cfg["lookback_windows"]
        onsets, onset_src = failure_onsets(df, lookback, incidents)
        signals = {
            "onset_source": onset_src, "onsets": int(len(onsets)), "lookback": str(lookback),
            "template_precursors": template_precursors(df, onsets, lookback),
            "metric_precursors": metric_precursors(wins, onsets, window, cfg["lookback_windows"]),
        }
        # evaluation uses the out-of-fold severity so labels never leak into the score
        eval_col = "sev_oof_expected" if "sev_oof_expected" in df else "sev_expected"
        eval_score = line_scores(df.assign(severity=(df[eval_col] * 3)))
        evaluation = evaluate(df, wins, eval_score, onsets, window, cfg["lookback_windows"])
        ingest_stats = read_json(PROCESSED / system / "ingest_stats.json")
        exploration = explore(df, ingest_stats, window)
        hotspots = entity_hotspots(df)

        out_dir = PROCESSED / system
        metrics.to_parquet(out_dir / "metrics.parquet", index=False)
        w = wins.copy()
        for c in ["stat_reasons", "novel_templates"]:
            w[c] = w[c].apply(json.dumps)
        w.to_parquet(out_dir / "windows.parquet", index=False)
        result = {
            "system": system, "name": profile.name, "category": profile["category"], "why": profile["why"],
            "window": window, "config": cfg,
            "exploration": exploration,
            "incidents": incidents,
            "early_signals": signals,
            "hotspots": hotspots,
            "evaluation": evaluation,
            "counts": {"windows": int(len(wins)), "flagged_windows": int(wins["flag"].sum()),
                       "incidents": len(incidents),
                       "by_severity": pd.Series([i.get("severity") for i in incidents]).value_counts().to_dict()},
        }
        write_json(result, out_dir / "analysis.json")
        return {"system": system, "path": str(out_dir / "analysis.json"), "incidents": len(incidents),
                "flagged_windows": int(wins["flag"].sum()), "window": window,
                "seconds": round(time.time() - t, 2)}

    # ---- query API used by the dashboard and (Day 2) by the advisor/correlation agents
    def analyze(self, system: str, start: str | None = None, end: str | None = None,
                min_severity: str = "SEV4") -> dict:
        res = read_json(PROCESSED / system / "analysis.json")
        inc = res["incidents"]
        if start:
            inc = [i for i in inc if i["end"] >= start]
        if end:
            inc = [i for i in inc if i["start"] <= end]
        inc = [i for i in inc if i.get("severity", "SEV4") <= min_severity]
        return {"system": system, "window": res["window"], "incidents": inc,
                "early_signals": res["early_signals"], "hotspots": res["hotspots"]}


class InsightAgent:
    name = "insight"

    def run(self, systems: list[str], use_llm: bool = False) -> dict:
        from .insights import summarize_system, summarize_overall
        from .report import write_reports
        t = time.time()
        analyses = {s: read_json(PROCESSED / s / "analysis.json") for s in systems}
        sev = read_json(PROCESSED / "severity_eval.json")
        for s, a in analyses.items():
            a["summary"] = summarize_system(a, use_llm=use_llm)
            write_json(a, PROCESSED / s / "analysis.json")
        overall = summarize_overall(analyses, sev)
        handoff = {
            "generated": pd.Timestamp.now().isoformat(timespec="seconds"),
            "note": "Day 1 -> Day 2 hand-off for the Correlation, Prediction and Advisor agents.",
            "severity_model": str(SeverityAgent.model_path.relative_to(PROJECT_ROOT)),
            "systems": {s: {
                "logs": f"data/processed/{s}/logs_scored.parquet",
                "metrics": f"data/processed/{s}/metrics.parquet",
                "windows": f"data/processed/{s}/windows.parquet",
                "window": a["window"],
                "top_incidents": [{k: i[k] for k in ["id", "severity", "start", "end", "top_services", "top_entities"]}
                                  for i in a["incidents"][:5]],
                "precursor_templates": [p["template_id"] for p in a["early_signals"]["template_precursors"]],
                "elevated_metrics": [m["metric"] for m in a["early_signals"]["metric_precursors"] if m["elevated"]],
            } for s, a in analyses.items()},
        }
        write_json(handoff, PROCESSED / "day2_handoff.json")
        paths = write_reports(analyses, sev, overall)
        return {"reports": paths, "overall": overall, "seconds": round(time.time() - t, 2)}
