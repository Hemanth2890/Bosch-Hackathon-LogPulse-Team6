# LogPulse: Log Analysis Agent (Bosch AI Hackathon, Team 6)

LogPulse reads application and infrastructure logs, finds unusual behaviour and error spikes, grades every finding **High / Medium / Low**, and backs it with the **real log lines as evidence**. It also reports which signals rise **before** failures, checked against chance.

This repository is **Day 1, Milestone 2: Anomaly Detection**:

| Milestone 2 objective | Where |
|---|---|
| Build the Log Analysis Agent | `backend/agents/log_analysis_agent.py` |
| Detect unusual patterns and error spikes | `backend/detection/` (4 detectors + false-alarm filter) |
| Identify early warning signals with evidence | `backend/detection/early_signals.py` |

**Results:** [`results/RESULTS.md`](results/RESULTS.md) (12 charts, key numbers, honest limits).

**Web UI (Day 2):** every agent's tested results, findings and evidence. Start it with
`docker compose up --build -d` and open http://localhost:8080. After changing an agent, run
`python -m integration.reports --tests` and refresh. See [`web/README.md`](web/README.md).

**Dashboard (Day 3):** the same command also starts the LogPulse API (port 8000). The web UI then has:
- **How it works**: each agent, how it is measured, and its result vs its baseline.
- **Live demo**: replays a real log window, runs the real agents through the orchestrator step by step, and shows
  the incident, root cause, risk, actions, the log lines behind them and explanation heatmaps.
- **Ask**: the Advisor. Gemini only turns the question into a query and words the answer; the orchestrator
  (`backend/orchestration/evidence.py`) collects the evidence. Answers citing ids not in the evidence are replaced.
  Put a free key from https://aistudio.google.com/apikey in a `.env` file at the repository root:
  `GEMINI_API_KEY=...` (never commit it). Without a key, rules and templates answer from the same evidence.

The live demo reuses the full run's trained prediction model and history from `data/processed/` (not in git).
On a fresh clone, run the full pipeline once (about 10 minutes):
`docker compose run --rm pipeline python -m backend.orchestration.orchestrator openstack bgl`.

---

## Results at a glance

Full datasets, checked against their real labels:

| | BGL supercomputer (4.7M log lines, 215 days) | OpenStack cloud (208k log lines) |
|---|---|---|
| Real failures detected | **96.4%** of 614 | **4 of 4** failing VMs |
| High alerts that are real | **86%** | 80% |
| False High alerts | **0.21 per day** | 0.37 per day |
| Early warning | High alerts come before **6.8%** of failures vs **1.6%** at random moments (**about 4× chance**) | none (slow VMs give no prior sign in the logs) |
| Warning signs (high **and** rising before failures) | errors 8.6×, fatal events 7.6×, restarts 4.6× | none |

---

## Quick start

Needs Python 3.11+ and **Git LFS** (the data files are stored with LFS).

```powershell
git lfs install
```

```powershell
git clone https://github.com/Hemanth2890/Bosch-Hackathon-LogPulse-Team6.git
```

```powershell
cd Bosch-Hackathon-LogPulse-Team6
```

```powershell
pip install -r requirements.txt
```

If the `.parquet` files are tiny text files (LFS pointers), fetch the real data:

```powershell
git lfs pull
```

Run the whole pipeline with the orchestrator. It runs the 4 agents in order, checks each hand-off, publishes for the dashboard and web UI, and writes `llm_context.json` / `.md` (everything an LLM needs, in one file). See [`playbooks/orchestrator.md`](playbooks/orchestrator.md).

```powershell
python -m backend.orchestration.orchestrator openstack bgl
```

Or run one agent from the repository root:

```powershell
python -m backend.agents.log_analysis_agent openstack
```

```powershell
python -m backend.agents.log_analysis_agent bgl
```

Rebuild the charts and `results/RESULTS.md`:

```powershell
python -m backend.agents.make_results
```

Run the tests:

```powershell
python -m pytest -q tests
```

| Dataset | Run time | Memory |
|---|---|---|
| OpenStack | ~2 s | small |
| BGL | ~2 min | ~3 GB |

---

## Data

| File | Contents |
|---|---|
| `events_bgl.parquet` | BGL logs: 4,747,950 events, labels per line (real alerts) |
| `events.parquet` | OpenStack logs: 207,636 events, labels per VM (4 injected failures) |
| `entities.parquet` | One row per OpenStack VM with lifecycle timings |
| `schema.py`, `SCHEMA.md` | The team schema every table follows (`events`, `windows`, `entities`, `incidents`, `anomalies`, `predictions`) |

To rebuild the event tables from raw Loghub logs:
- **BGL:** `python -m backend.ingestion.bgl_adapter <BGL.log> events_bgl.parquet`
- **OpenStack:** `python openstack_adapter.py <folder with the OpenStack logs>`

---

## How the agent works

### 1. Input
One row per log line:
- **identity:** `event_id`, time, service, host/rack
- **content:** level (INFO / WARN / ERROR / FATAL) and message template
- **measurements:** latency, HTTP status, VM durations
- **`label`:** the real answer. It is used **only for scoring**, never for detection.

### 2. Time windows (`backend/features/window_features.py`)
The timeline is cut into **5-minute windows**. Per window the agent counts:
- events, warnings, errors and fatal events, and the error rate
- new message types, timeouts and restarts
- p50/p95 latency and HTTP 4xx/5xx

It does this for the whole system, the busiest services and the busiest racks.

**Coverage:** how much of the window the log actually covers. The first and last window of a log file are only partly filled, so they are not read as a traffic drop.

### 3. Four detectors (`backend/detection/`)

| Detector | How it works | What it catches |
|---|---|---|
| **Robust z-score** (`statistical_detector.py`) | `z = (value − median of the previous 20 windows) / spread`, with spread = 1.4826 × median absolute deviation; flagged at **z ≥ 3.5**. Only past windows are used | error and fatal spikes, latency increases, 5xx, timeouts, new message types |
| **Isolation Forest** (`iforest_detector.py`) | unsupervised ML model (100 trees × 256 samples) on each window's mix of message types + metrics; flags the 2% most unusual windows | unusual *combinations* that no single number shows |
| **Novelty** (`incident_builder.py`) | a WARN/ERROR/FATAL message type seen for the first time (after the first 20% of the log) | new kinds of failure |
| **Duration** (`duration_detector.py`) | robust z-score of each VM's spawn time across all VMs; flagged at **z ≥ 5** | slow VMs, OpenStack's failures, which log no errors at all |

**Why median, not mean:** one big earlier spike pulls the mean and standard deviation up and hides the next spike. The median is not affected.

### 4. False-alarm filter and merging (`backend/detection/incident_builder.py`)
A flagged window becomes an **anomaly** only if:
1. **2 or more detectors agree**, or
2. one problem metric is **extreme** (robust z ≥ 7), or
3. a **new ERROR/FATAL message type** appears.

Then:
- **No file-edge alerts:** half-empty windows (coverage < 0.5) cannot trigger on volume, rate or latency.
- **One fault, one alert:** anomaly windows next to each other merge into one anomaly, so an alert storm becomes a single alert.
- **Result on BGL:** 6,079 flagged windows become 2,301 that pass the filter.

### 5. Evidence and severity (`backend/detection/severity_classifier.py`)
- **Evidence:** every anomaly keeps up to 5 `event_id`s of real log lines (highest level first, one per message type), plus the metric values and an explanation.
- **Severity:** a points score, with the reasons listed on every anomaly:

| Condition | Points |
|---|---|
| worst level FATAL / ERROR / WARN | +3 / +2 / +1 |
| 10 or more fatal events | +1 |
| 20+ hosts or 3+ services hit / 5+ hosts or 2+ services | +2 / +1 |
| each extra detector that agrees | +1 |
| never-seen message type | +1 |
| lasted 3+ windows (15 min) | +1 |
| p95 latency more than 2× normal | +1 |
| VM spawn-time z ≥ 15 / ≥ 10 / ≥ 5 | +7 / +4 / +2 |

**High ≥ 7 · Medium 4–6 · Low ≤ 3**

### 6. Early-warning signals (`backend/detection/early_signals.py`)

**Warning signs.** The agent compares the **25 minutes before** each real failure with normal windows. A metric counts as a warning sign only if it is:
- **high**: at least 1.5× normal, **and**
- **rising**: at least 1.5× its level about an hour earlier

A metric that is high all the time is background, not a warning. Each warning sign lists the `event_id`s of the earlier log lines as evidence.

**Early warnings.** For each real failure, the agent records the first alert at least one window before it (up to 60 min), with its lead time. Each is typed:
- **`precursor`**: the system still looked healthy
- **`earlier_failure`**: an earlier failure came first

They are saved to `early_warnings.json`.

**Chance check.** The agent measures how often a **random normal moment** also has an alert in the same span before it. Early-warning figures are presented only when they clearly beat that chance rate.

### 7. Evaluation (`backend/evaluation/`)
- **Ground truth:** `ground_truth.py` builds the real failures from the labels.
  - **BGL:** alert lines less than 30 min apart form one failure.
  - **OpenStack:** one failure per labelled VM.
- **Scoring:** `evaluate.py` reports:
  - detection %
  - precision overall, for High only and per severity
  - false alarms per day
  - early detection vs chance
  - VM-level recall and precision

### 8. Output (`data/processed/<dataset>/`, recreated on every run)

| File | Contents |
|---|---|
| `windows.parquet` | every window's metrics (team schema) |
| `entities.parquet` | VM lifecycles with duration z-scores (OpenStack) |
| `anomalies.parquet` | every anomaly: time, detector, signal, severity, explanation, evidence `event_id`s, early-warning link |
| `incidents.parquet` | the real failures from the labels |
| `early_warnings.json` | each alert that came before a failure, and how early |
| `summary.md` / `summary.json` | top anomalies with the real log lines, affected services / hosts / racks, warning signs, evaluation |

`backend/agents/make_results.py` turns these into `results/`: **12 charts**, `RESULTS.md`, `metrics.csv`, summaries and early-warning lists.

The agent is LangGraph-ready: `LogAnalysisAgent().run({"dataset": "bgl"})` returns a state update.

---

## Configuration (`configs/analysis.yaml`)

| Setting | Value | Meaning |
|---|---|---|
| `window` | 5min | window size |
| `history_windows` | 20 | baseline = previous 20 windows (100 min) |
| `z_threshold` | 3.5 | robust z-score that flags a metric |
| `iforest_trees` / `iforest_max_samples` / `iforest_contamination` | 100 / 256 / 0.02 | Isolation Forest size and share of windows flagged |
| `duration_z_threshold` | 5.0 | robust z that flags a slow VM |
| `min_coverage` | 0.5 | windows less than half covered by the log are not flagged for volume / rate / latency |
| `incident_gap_windows` | 1 | anomaly windows at most 1 apart are merged |
| `lookback_windows` | 5 | warning-sign look-back (25 min) |
| `min_ratio` | 1.5 | a warning sign must be ≥ 1.5× normal and ≥ 1.5× an hour earlier |
| `min_lead_s` / `min_lift` | 60 / 2.0 | a warning message must come ≥ 60 s before the failure and be ≥ 2× more common than at random |
| `early_warning_horizon` | 60min | how far before a failure an alert still counts as its early warning |
| `gt_gap` | 30min | labelled lines closer than this form one real failure (scoring only) |

---

## Repository layout

```
schema.py, SCHEMA.md              team data schema (all tables)
openstack_adapter.py              OpenStack raw logs -> events table
events.parquet, events_bgl.parquet, entities.parquet   data (Git LFS)
configs/analysis.yaml             agent settings
backend/
  config.py                       paths + settings
  ingestion/bgl_adapter.py        BGL raw logs -> events table
  features/                       window_features.py, entity_features.py
  detection/                      statistical_detector.py, iforest_detector.py, duration_detector.py,
                                  incident_builder.py, severity_classifier.py, early_signals.py
  evaluation/                     ground_truth.py, evaluate.py
  agents/                         log_analysis_agent.py, insights.py, make_results.py
  enrichment/                     service topology (for Day 2 root cause)
data/metadata/topology/           BGL and OpenStack topology configs
tests/                            pytest suite
results/                          charts + RESULTS.md for the presentation
```

---

## Limits

- **Most failures are caught as they happen, not before.** Only High alerts beat chance as early warnings, for 6.8% of BGL failures. Better early warning is Day 2's prediction work.
- **Low-severity anomalies are mostly noise** (13% real on BGL). Alert on High, review Medium.
- **OpenStack's labels cover only the 4 injected VMs**, so the real latency and keystone (HTTP 503) spikes the agent finds in the "normal" files count as false alarms.
- **Thresholds are hand-set**, not learned. They are documented above and can be tuned in `configs/analysis.yaml`.
