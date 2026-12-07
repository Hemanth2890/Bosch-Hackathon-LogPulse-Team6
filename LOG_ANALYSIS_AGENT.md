# Log Analysis Agent (Day 1, Milestone 2)

```powershell
pip install -r requirements.txt
python -m backend.agents.log_analysis_agent openstack bgl
python -m pytest -q tests
```

Reads `events.parquet` (OpenStack) / `events_bgl.parquet` (BGL), found next to this folder or one level up. Writes schema tables to `data/processed/<dataset>/`: `windows`, `entities`, `incidents` (ground truth), `anomalies`, plus `summary.json`, `summary.md` and `early_warnings.json`.

| Step (slide) | File |
|---|---|
| 1–2 ingest / parse | `backend/ingestion/bgl_adapter.py` (new), `../openstack_adapter.py` (duration_kind fixed) |
| 3 key events & metrics | `backend/features/window_features.py` (windows table, empty windows kept, restart/timeout counts), `entity_features.py` (VM lifecycle) |
| 4 detect anomalies | `backend/detection/statistical_detector.py` (past-only robust z), `iforest_detector.py` (100 trees × 256 samples), `duration_detector.py` (VM spawn time), `incident_builder.py` (false-alarm gate, merge, evidence → `anomalies`), `severity_classifier.py` (Low/Medium/High with reasons), `early_signals.py` |
| evaluation | `backend/evaluation/ground_truth.py` (incidents from labels), `evaluate.py` |
| 5 summarize | `backend/agents/insights.py` |
| agent | `backend/agents/log_analysis_agent.py` (`analyze(dataset)`, `run(state)` = LangGraph node) |

Settings: `configs/analysis.yaml` (window per dataset, thresholds). No LLM decides anything; no model needs training beyond the Isolation Forest (seconds).

## Accuracy checks built in

- **File edges**: the first/last window of each log file is only partly covered (`f_coverage` in `windows`). Volume, rate and latency are not flagged there, so a file ending is not reported as a traffic drop.
- **Severity**: a VM lifecycle duration at robust z >= 15 is High on its own (the OpenStack failures log no errors).
- **Early warnings** (`early_warnings.json`, `f_early_warning_for` / `f_lead_min` in `anomalies`): for each labelled incident, the first anomaly up to `early_warning_horizon` before it, typed `precursor` (system still looked healthy) or `earlier_failure` (an earlier failure on the same system).
- **Chance check**: every early-warning figure is compared with how often a random incident-free moment has an alert in the same span (`chance_pct`, `early_chance_pct`). The summary states a verdict; figures that do not beat chance must not be presented as early warnings.
- **Precursors**: a metric counts only if it is >= `min_ratio` x normal just before failures AND still rising vs a little earlier (otherwise it is background); a message type only if its median lead is >= `min_lead_s` and lift >= `min_lift`. Each comes with evidence `event_id`s.
