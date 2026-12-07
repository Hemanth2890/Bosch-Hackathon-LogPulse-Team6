# Log Analysis Agent (Day 1, Milestone 2)

```powershell
pip install -r requirements.txt
python -m backend.agents.log_analysis_agent openstack bgl
python -m pytest -q tests
```

Reads `events.parquet` (OpenStack) / `events_bgl.parquet` (BGL), found next to this folder or one level up. Writes schema tables to `data/processed/<dataset>/`: `windows`, `entities`, `incidents` (ground truth), `anomalies`, plus `summary.json` and `summary.md`.

| Step (slide) | File |
|---|---|
| 1–2 ingest / parse | `backend/ingestion/bgl_adapter.py` (new), `../openstack_adapter.py` (duration_kind fixed) |
| 3 key events & metrics | `backend/features/window_features.py` (windows table, empty windows kept, restart/timeout counts), `entity_features.py` (VM lifecycle) |
| 4 detect anomalies | `backend/detection/statistical_detector.py` (z-score = (value − mean) / std over the previous 20 windows, 3-sigma rule, plus robust median/MAD z), `iforest_detector.py` (100 trees × 256 samples), `duration_detector.py` (VM spawn time), `incident_builder.py` (false-alarm gate, merge, evidence → `anomalies`), `severity_classifier.py` (Low/Medium/High with reasons), `early_signals.py` |
| evaluation | `backend/evaluation/ground_truth.py` (incidents from labels), `evaluate.py` |
| 5 summarize | `backend/agents/insights.py` |
| agent | `backend/agents/log_analysis_agent.py` (`analyze(dataset)`, `run(state)` = LangGraph node) |

Settings: `configs/analysis.yaml` (window per dataset, thresholds). No LLM decides anything; no model needs training beyond the Isolation Forest (seconds).

Every anomaly explanation shows value, mean, std and z-score; `data/processed/<dataset>/window_scores.parquet` holds mean_*, std_*, z_* (standard) and zr_* (robust) for every window and metric.
