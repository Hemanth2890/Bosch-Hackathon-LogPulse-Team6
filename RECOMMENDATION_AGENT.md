# Recommendation Agent (Day 2, Agent 5: recommendations)

```powershell
python -m backend.agents.log_analysis_agent openstack bgl      # Agent 1 (anomalies)
python -m backend.agents.correlation_agent openstack bgl       # Agent 2 (rca)
python -m backend.prediction.schema_adapter openstack bgl      # prediction, in the schema (optional)
python -m backend.agents.recommendation_agent openstack bgl    # this agent
python -m pytest -q tests/test_recommendation_agent.py tests/test_prediction_schema_adapter.py
```

For every anomaly (and every predicted risk that has proven skill) it answers: **what to do first, where, how sure we are, and how long recovery usually takes.** Every recommendation cites real log lines (`event_id`). It is a rule-based script: no LLM, nothing trained. Labels are used only to score the result.

| Part | File |
|---|---|
| Fault patterns → actions (23 rules) | `backend/recommendation/playbook.py` |
| Reading the log lines behind an alert | `backend/recommendation/evidence.py` |
| Diagnosis, confidence, priority, target | `backend/recommendation/recommender.py` |
| Output table + paste-ready `schema.py` snippet | `backend/recommendation/recommendation_table.py` |
| Loading inputs | `backend/recommendation/inputs.py` |
| Scoring against labels | `backend/recommendation/evaluate.py` |
| Agent + LangGraph node | `backend/agents/recommendation_agent.py` (`analyze(dataset)`, `run(state)`) |
| Prediction agent → schema `predictions` | `backend/prediction/schema_adapter.py` (prediction code unchanged) |

Settings: `configs/recommendation.yaml`.

## Inputs (first one found is used)

| Input | Where | Needed? |
|---|---|---|
| anomalies | `data/processed/<ds>/anomalies.parquet` → `data/published/<ds>/anomalies.parquet` | yes |
| events | the full events file Agent 1 used (`events_bgl.parquet`, `events.parquet`) → `data/published/<ds>/events.parquet` | yes |
| RCA | `data/processed/<ds>/rca.parquet` (Agent 2) | no: without it there is no incident link or RCA location |
| predictions | `data/processed/<ds>/predictions.parquet` + `prediction_report.json` | no: used only when proven (below) |
| labelled failures | `data/processed/<ds>/incidents.parquet` → `data/published/<ds>/ground_truth.parquet` | only for past recovery times and scoring |

RCA's `f_gt_incident_ids` (labels) is never read. Anything missing is written to `recommendation_report.json` → `inputs.notes`, never silently skipped.

## How it works

### 1. Read the lines behind the alert (`evidence.py`)
For an anomaly: its window and scope (all / rack / node / service / VM). For a predicted risk: the 30 min before it. Only fault lines count (ERROR/FATAL; else WARN).

### 2. Diagnose (`playbook.py`, `recommender.diagnose`)
Each fault line is matched against the playbook's regexes; the first match wins. The rule that explains most lines is the diagnosis. Signal rules (slow VM spawn, API latency, log storm, new templates, error burst) win only when no message rule explains at least 50% of the fault lines, or when the winning rule is routine output.

### 3. Confidence
`confidence = rule precision × share of fault lines explained`, capped at 0.95.
Rule precision is learned **only on the first 60% of time**: share of earlier anomalies with this diagnosis that hit a labelled failure, smoothed toward the rule's prior with 10 pseudo-cases. Generic rules start low.

### 4. Target
The rule's own target (e.g. keystone) → RCA's root-cause location → the OpenStack compute host (+ VM) → the node if ≤ 2 nodes → the midplanes → the scope.

### 5. Priority
`priority_score = urgency × confidence × action weight`. Urgency comes from the anomaly severity (High 1.0 / Medium 0.6 / Low 0.3); predicted risks are discounted ×0.8. High ≥ 0.45, Medium ≥ 0.2. Routine output is pushed down ×0.2.

### 6. Expected recovery
Median duration of **past** labelled incidents of the same category (at least 3), else the playbook estimate. `recovery_basis` says which.

### 7. Predictions: used only when proven
`use_predictions: proven` (default) reads `prediction_report.json`. Predictions are used only if the held-out PR-AUC is ≥ 1.25 × the best baseline (chance, or "this component often fails"). `always` / `never` override this.

## Output (`data/processed/<dataset>/`)

| File | What |
|---|---|
| `recommendations.parquet` | up to 3 ranked actions per anomaly / predicted risk; checked with the team's `schema.validate` |
| `recommendation_report.json` | inputs and notes, settings, counts, split, rule precision, evidence check, evaluation, top actions |
| `recommendation_summary.md` | the same, readable |

Columns: `rec_id, dataset, source_kind, source_id, incident_id, scope, scope_value, as_of, rank, category, action_type, action, target, approval_required, priority, priority_score, confidence, expected_impact, expected_recovery_s, recovery_basis, reason, invalidated_if, evidence_event_ids`.

`action_type` is one of diagnose / mitigate / fix / monitor / no_action. Mitigate and fix need approval.

Example (BGL):
> **High · diagnose · conf 0.95** — 510 I/O nodes lost their stream at once: check the shared network switch / service node, not each node. Target: R02-M1, R27-M1, R20-M1 (+61 more). Reason: ciod lost its stream on 1020 of 1024 fault lines; linked to RCA BGL-C0002; 45 of 45 earlier anomalies with this diagnosis were real faults. Invalidated if: the errors come from one job the user killed on purpose. Evidence: `bgl:BGL:14726` …

## Results (full data, held-out last 40% of time)

**BGL** (17 s): 1,488 anomalies → 2,549 recommendations. All 1,488 are linked to an RCA incident. 10,172 evidence ids are cited and 0 are missing from the events.

| Check | Agent | Baseline |
|---|---|---|
| Diagnosis top-1 on anomalies that hit a real failure (n=229) | **0.86** | 0.275 (always `hardware_memory_error`) |
| Recovery estimate, median error (n=197) | **5.0×** | 9.2× (overall median) |
| Recovery estimate within 3× | **38.6%** | 22.8% |
| Confidence separates real failures from false alarms (AUC) | **0.918** | 0.5 |
| Share of first actions that were real failures: High / Medium / Low | **97% / 61% / 22%** | 39.8% overall |

**OpenStack**: 11 anomalies → 26 recommendations, all linked to RCA, 0 missing evidence. The held-out period has no labelled failure, so **no accuracy is claimed**.

## Limits
- **Predictions are not used today.** On BGL the prediction model's held-out PR-AUC is 0.037 vs 0.035 for "this component often fails" (chance 0.011). Inside one component its ROC is 0.49–0.58. When predictions were forced on, their recommendations were followed by a real incident 5.6% of the time vs 5.3% chance. On OpenStack the test period has no incidents, so skill cannot be measured.
- Recovery "actual" is first-to-last labelled line of an incident: a proxy, not a real repair time.
- The most common miss is BGL interconnect errors diagnosed as kernel crashes (8 of 229).
- The playbook covers BGL and OpenStack messages. A new system needs new rules in `playbook.py` (`check()` validates them; the tests run it).

## HOW TO ADD (for the schema owner)

`schema.py` has no `recommendations` (or `rca`) table yet. The agent registers it in memory (`ensure_registered()`), so it runs today. To make it permanent, paste `schema_recommendations_snippet.txt` into `schema.py`; the RCA agent ships its own snippet.

New files: `backend/recommendation/*`, `backend/agents/recommendation_agent.py`, `backend/prediction/schema_adapter.py`, `configs/recommendation.yaml`, `tests/test_recommendation_agent.py`, `tests/test_prediction_schema_adapter.py`, `schema_recommendations_snippet.txt`, this file.

Changed outside this agent: **one line** in `backend/correlation/topology.py` (`hosts()`). The branch's `bgl_topology.yaml` stores a host *count*, and RCA crashed iterating it. This needs the RCA owner's OK.
