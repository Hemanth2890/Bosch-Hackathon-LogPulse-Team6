# Agent and dashboard integration

## Architecture

```
data/processed/<ds>/events.parquet        (pipeline output, local, not committed)
        |
backend/agents/log_analysis_agent.py      the Agent: detection, severity, evaluation, early signals
        |
integration/adapters/log_analysis_agent.py   the only code that knows the Agent's internals
        |  AgentRun (integration/contract.py), checked by validate()
integration/publish.py
        |
data/published/<ds>/                      committed, about 5 MB in total
        |
dashboard/streamlit_app.py                Streamlit, reads only data/published/
```

The Agent's code is not modified. The adapter reads its results by wrapping the one call
(`insights.summarize`) that receives them, then calls the original.

## Published files

| File | Content |
|---|---|
| `manifest.json` | Contract version, Agent name, publish time, Agent settings, row counts |
| `summary.json` | Dataset facts, detection counts, evaluation, most affected, early signals (`SUMMARY_KEYS`); optionally log levels and services, baselines, the detection funnel, precision per severity and per window, and the early-warning verdict (`SUMMARY_OPTIONAL`) |
| `anomalies.parquet` | One row per anomaly (`ANOMALY_COLUMNS`); `score_pct` puts the Agent's score on 0 to 1 by rank |
| `windows.parquet` | Per-window metrics for the whole system, plus the detector's baseline per metric when the Agent provides it (`mean_`, `std_`, `z_`, `zr_` columns; the current Agent does not) |
| `ground_truth.parquet` | Labelled incidents, when the dataset has labels |
| `early_warnings.parquet` | Optional. Each labelled incident an anomaly came before: lead time, and whether it was a precursor or an earlier failure |
| `entities.parquet` | Optional. Per-entity lifecycles with phase durations and z-scores (OpenStack VMs) |
| `events.parquet` | Every evidence line plus 10 lines either side (`is_evidence` marks the cited ones) |

The full logs are not deployed. The Log explorer on the hosted app searches the published lines;
locally, `LOGPULSE_FULL_EVENTS=true` searches everything.

Parquet files under `data/published/` are stored as plain files, not Git LFS
(`data/published/.gitattributes`), so Streamlit Cloud can read them.

## Checks

`tests/test_dashboard_integration.py`:

- incomplete Agent output is rejected;
- a made-up second Agent, with none of the optional files, publishes and drives every page with no dashboard change;
- every evidence id in the published anomalies is readable;
- the Incidents page's early / detected / missed counts equal the Agent's own evaluation;
- every early warning cites a published anomaly, and the counts equal the Agent's summary;
- every page renders on both datasets without an exception, and shows its own title (not a fallback).

## Results with the current Agent (main at 63c7094, robust z-score version)

| | BGL | OpenStack |
|---|---|---|
| Anomalies | 1,481 | 11 |
| Labelled incidents | 614 | 4 |
| Detected | 96.4% | 100% |
| Caught early | 13.4% (median lead 20 min) | 0% |
| Precision | 0.507 | 0.455 |

OpenStack matches `results/openstack_summary.json` exactly. BGL here has 1,481 anomalies against
1,488 in `results/bgl_summary.json` (early 13.4% against 13.7%, precision 0.507 against 0.505). The Isolation Forest is seeded,
so the difference most likely comes from the local BGL events parquet or library versions
(scikit-learn 1.9.0, pandas 2.3.3 here). Worth regenerating from one machine before the demo.

## Not built yet, shown honestly

- **Correlation** of anomalies into incidents without labels. Incidents are ground truth for now.
- **Prediction.** No page yet. When the stage exists, publish `predictions.parquet` (schema in
  `schema.py`) and add a page under `dashboard/views/`.
- **Conversational Agent / root cause / recommendations.** Investigation lays out the evidence;
  an "Ask the Agent" panel appears only when `LOGPULSE_ADVISOR_URL` points at a service that
  implements `docs/API.md`.

## Issues for the Agent owner

- The Isolation Forest is fitted on all windows, including later ones, so its scores use the
  future. Fitting on a past-only or training split would remove the leakage.
- The Agent's anomaly score is not on a fixed scale; the dashboard ranks it (`score_pct`).
- OpenStack uses 5-minute windows; the brief asked for 1 minute.
- `tests/test_evaluation.py` (outside the Agent) imports `logpulse.registry`, which is not in
  `main`, and fails.
