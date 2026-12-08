"""The dashboard data contract: the only thing the dashboard knows about the Agent.

Any Agent can drive the dashboard by producing an `AgentRun` through an adapter in
integration/adapters/. `publish()` validates the run against this contract and writes
data/published/<dataset>/. The dashboard reads those files and nothing else.

Files (all written by integration/publish.py):
    summary.json         SUMMARY_KEYS below (dataset facts, detection counts, evaluation, early signals)
    anomalies.parquet    ANOMALY_COLUMNS (list-valued fields stored as JSON strings)
    windows.parquet      WINDOW_REQUIRED, plus any of WINDOW_OPTIONAL
    events.parquet       schema.py `events` columns + is_evidence (evidence lines and their context)
    ground_truth.parquet schema.py `incidents` table, optional (only for labelled datasets)
    early_warnings.parquet EARLY_WARNING_COLUMNS, optional: labelled incidents an anomaly came before
    entities.parquet     ENTITY_COLUMNS, optional: per-entity lifecycles (OpenStack VMs)
    manifest.json        provenance: adapter, inputs, counts, contract version
    AGENT_FILES below    optional Day 2 outputs (root causes, risk forecast, actions), written by
                         integration/publish_agents.py; each page that needs one says so when it is missing

Change this file only together with the dashboard, and bump CONTRACT_VERSION.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

CONTRACT_VERSION = "1.2"
SEVERITIES = ("Low", "Medium", "High")

ANOMALY_COLUMNS = {
    "anomaly_id": "unique id, cited everywhere",
    "kind": "window | entity (what was abnormal: a time window or one entity's lifecycle)",
    "scope": "all | service | rack | entity ...",
    "scope_value": "ALL, nova-api, R30, a VM id ...",
    "start": "timestamp", "end": "timestamp",
    "detector": "detectors that fired, joined with +, e.g. robust_z+iforest",
    "signal": "main metric: latency | error_rate | fatal_events | error_events | volume | new_template | "
              "warnings | timeouts | http_5xx | template_mix | duration:<kind>",
    "score_raw": "the Agent's own score (scale is Agent-specific)",
    "score_pct": "percentile of score_raw within the dataset, 0..1 (comparable across Agents)",
    "severity": "Low | Medium | High",
    "points": "severity points (int), or -1 if the Agent does not use points",
    "severity_breakdown": "JSON list of strings: why this severity",
    "reasons": "JSON list of strings: why it was flagged, most important first",
    "is_transient": "bool",
    "features": "JSON object of numbers the Agent used (free form)",
    "services": "JSON object {service: count}", "hosts": "JSON object {host: count}",
    "racks": "JSON object {rack: count}",
    "evidence_event_ids": "JSON list of event_id (must exist in events.parquet)",
    "explanation": "one line, human readable",
}
WINDOW_REQUIRED = ["window_start", "window_end", "n_events", "n_error"]
WINDOW_OPTIONAL = ["n_warn", "n_fatal", "error_rate", "n_new_templates", "n_hosts", "latency_p50_ms",
                   "latency_p95_ms", "n_status_5xx", "f_n_restart", "f_n_timeout", "label", "stat_score",
                   "if_score", "votes", "flag", "incident"]
# per-metric baseline the detector compared against, e.g. mean_n_error, std_n_error, z_n_error, zr_n_error
WINDOW_OPTIONAL_PREFIXES = ("mean_", "std_", "z_", "zr_")
SUMMARY_KEYS = {
    "dataset": "bgl | openstack",
    "window": "window size used by detection, pandas frequency string, e.g. 5min",
    "lookback_s": "seconds before a labelled incident in which a detection still counts",
    "events_total": "int", "start": "ISO time", "end": "ISO time", "n_templates": "int",
    "detection": "{windows, anomalies, ground_truth_incidents}",
    "evaluation": "{available: bool, incident_level?, incident_level_high?, entity_level?} "
                  "incident_level = {ground_truth, detected_pct, early_pct, median_lead_min, incidents, "
                  "false_alarms, false_alarms_per_day, precision}",
    "most_affected": "{services: [..], hosts: [..], racks: [..]}",
    "early_signals": "{source, lookback, metric_precursors: [{metric, pre_failure_mean, normal_mean, ratio, "
                     "elevated}], template_precursors: [{template_id, template, service, support, onsets, "
                     "precedes_pct, baseline_pct, lift, median_lead_s, is_failure_template, example_event_id}]}",
}

# Optional summary keys. The dashboard shows each one when present and leaves it out otherwise.
SUMMARY_OPTIONAL = {
    "overview": "{levels: {level: n}, services: {service: n}, hosts, labelled_events, anomalous_events}",
    "baselines": "{events_per_window_median, error_rate_median, latency_p50_ms, latency_p95_ms, busiest_window}",
    "detection.flagged_windows / incident_windows / by_severity": "windows any detector flagged, windows "
                                                                    "that passed the false-alarm gate, anomalies per severity",
    "evaluation.precision_by_severity": "{High|Medium|Low: share of anomalies that match a labelled incident}",
    "evaluation.window_level": "{any_flag|incident_gate: {precision, recall, f1, flagged, positives}}",
    "early_warnings": "{horizon, incidents, warned, warned_pct, precursor, precursor_pct, earlier_failure, "
                      "median_lead_min, median_lead_min_precursor, high_severity_precursors, chance_pct, "
                      "precursor_vs_chance, verdict}",
}
# Optional Day 2 agent outputs. Tables follow schema.py; label columns (f_*) are never published.
AGENT_FILES = {
    "rca.parquet": "schema `rca`: correlated incidents, ranked root causes, timeline (Correlation agent)",
    "predictions.parquet": "schema `predictions`, Medium and High risk rows only (Prediction agent)",
    "recommendations.parquet": "schema `recommendations`: ranked actions with evidence (Recommendation agent)",
    "agents.json": "{correlation|prediction|recommendation: status, evaluation, definition_of_done {summary, checks}}",
}
EARLY_WARNING_COLUMNS = ["incident_id", "incident_start", "label_type", "warning_anomaly_id", "warning_start",
                         "lead_min", "type"]   # type: precursor | earlier_failure
ENTITY_COLUMNS = ["entity_id", "entity_type", "first_ts", "last_ts", "n_events", "n_error", "label", "label_type"]
# plus any f_<phase>_s (duration) and f_<phase>_z (z-score) columns


@dataclass
class AgentRun:
    """What an adapter hands to publish(). Built in memory; validated before anything is written."""
    dataset: str
    agent: str                      # human-readable name of the Agent and adapter
    summary: dict                   # SUMMARY_KEYS
    anomalies: pd.DataFrame         # ANOMALY_COLUMNS
    windows: pd.DataFrame           # WINDOW_REQUIRED (+ optional)
    events_file: str                # full events parquet the evidence ids refer to
    event_order: pd.Series          # event_id of every event in time order (to pick context lines)
    ground_truth: pd.DataFrame | None = None
    raw_summary: dict = field(default_factory=dict)  # the Agent's own summary, kept for reference
    settings: dict = field(default_factory=dict)
    early_warnings: pd.DataFrame | None = None   # EARLY_WARNING_COLUMNS
    entities: pd.DataFrame | None = None         # ENTITY_COLUMNS (+ f_*_s, f_*_z)


class ContractError(ValueError):
    pass


def validate(run: AgentRun) -> None:
    missing = [k for k in SUMMARY_KEYS if k not in run.summary]
    if missing:
        raise ContractError(f"summary is missing {missing}")
    a = run.anomalies
    missing = [c for c in ANOMALY_COLUMNS if c not in a]
    if missing:
        raise ContractError(f"anomalies are missing columns {missing}")
    if a["anomaly_id"].duplicated().any():
        raise ContractError("anomaly_id is not unique")
    bad = set(a["severity"]) - set(SEVERITIES)
    if bad:
        raise ContractError(f"unknown severities {bad}")
    if len(a) and not a["score_pct"].between(0, 1).all():
        raise ContractError("score_pct must be within 0..1")
    missing = [c for c in WINDOW_REQUIRED if c not in run.windows]
    if missing:
        raise ContractError(f"windows are missing columns {missing}")
    if run.early_warnings is not None:
        w = run.early_warnings
        missing = [c for c in EARLY_WARNING_COLUMNS if c not in w]
        if missing:
            raise ContractError(f"early_warnings are missing columns {missing}")
        unknown = set(w["warning_anomaly_id"]) - set(a["anomaly_id"])
        if unknown:
            raise ContractError(f"early_warnings cite {len(unknown)} anomalies that are not published")
    if run.entities is not None:
        missing = [c for c in ENTITY_COLUMNS if c not in run.entities]
        if missing:
            raise ContractError(f"entities are missing columns {missing}")
