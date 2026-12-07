# LogPulse: multi-agent log intelligence (Bosch AI Hackathon)

LogPulse reads raw application and infrastructure logs and tells an on-call engineer three things:

1. **How serious is each event?** Every line from every system is graded on one scale: INFO, WARN, ERROR or CRITICAL.
2. **Is something abnormal happening right now?** Unusual time windows are grouped into incidents, each given a severity from SEV1 to SEV4, with the log lines that prove it.
3. **What shows up before things break?** These are early-warning signals, which become the inputs to Day 2's prediction.

Four agents do the work, and **LangGraph** orchestrates them. Day 1 runs on one dataset from each of the six [Loghub](https://github.com/logpai/loghub) system categories.

**Contents**
1. [Quick start](#1-quick-start)
2. [Datasets and labels](#2-datasets-and-labels)
3. [How it works: the big picture](#3-how-it-works-the-big-picture)
4. [Follow one log line through the pipeline](#4-follow-one-log-line-through-the-pipeline)
5. [LangGraph in depth](#5-langgraph-in-depth)
6. [The agents in detail](#6-the-agents-in-detail)
7. [Results](#7-results)
8. [Presenting Milestone 1 on its own](#8-presenting-milestone-1-on-its-own)
9. [Output files](#9-output-files)
10. [Adding a new system](#10-adding-a-new-system)
11. [Limits](#11-limits)
12. [Team split and project layout](#12-team-split-and-project-layout)

---

## 1. Quick start

Run these in PowerShell from the project folder. Using a virtual environment keeps these packages separate from your other Python projects, and everyone on the team gets the same versions.

```powershell
python -m venv .venv
```

```powershell
.\.venv\Scripts\Activate.ps1
```

If PowerShell says "running scripts is disabled", run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, then activate again.

```powershell
pip install -r requirements.txt
```

```powershell
git clone --depth 1 https://github.com/logpai/loghub.git data/raw/loghub
```

Then run it:

| Command | What it does |
|---|---|
| `python run_day1.py` | Runs the whole Day 1 pipeline through LangGraph (about 15 s on the 2k samples). Each agent's step prints live |
| `streamlit run app.py` | Opens the dashboard at http://localhost:8501 |
| `start reports\day1_report.html` | Opens the self-contained checkpoint report |
| `python -m pytest -q` | Runs the 16 tests |
| `python run_day1.py --graph` | Prints the LangGraph diagram (Mermaid) |
| `python run_day1.py --no-graph` | Runs the same agents in sequence, without LangGraph |
| `python run_day1.py --systems bgl openstack` | Runs only some systems |
| `python scripts/download_full.py` | Downloads the full BGL and OpenStack datasets from Zenodo; the next run picks them up automatically |
| `docker build -t logpulse .` then `docker run -p 8501:8501 logpulse` | Runs everything in a container and serves the dashboard |

---

## 2. Datasets and labels

Loghub has 19 datasets in 6 system categories. We use **the most suitable one from each category**:

| Category | Dataset | Why this one, and not the others in its category | Labels |
|---|---|---|---|
| Supercomputers | **BGL** (Blue Gene/L) | The only repo sample with real per-line anomaly labels (143 alerts, 12 alert types); node and rack IDs; 7 months. HPC has no labels; Thunderbird is 29.6 GiB and its 2k sample contains no alerts | **gold** |
| Distributed systems | **OpenStack** | Three cooperating services (nova-api, nova-compute, nova-scheduler), request IDs and real API latency. HDFS has only per-block session labels and one service; Hadoop labels whole jobs | silver (gold on the full download) |
| Operating systems | **Linux** syslog | Kernel, auth, ftp and cron events, failure vocabulary and remote IPs. The Windows sample is 100% CBS "Info"; Mac is noisy desktop logging | silver |
| Mobile systems | **Android** | Native V/D/I/W/E levels and many framework components. HealthApp has no levels | silver |
| Server applications | **OpenSSH** | A real brute-force attack: failed logins, invalid users and break-in warnings, each tied to an IP. Apache has only 6 templates | silver |
| Standalone software | **Proxifier** | The only standalone dataset; per-application connection errors | silver |

**Gold vs silver labels.**
- **Gold** is the dataset's own ground truth. Only BGL has it in the repo samples: the first column of each line is `-` (normal) or an alert type such as `KERNDTLB`.
- **Silver** labels are for the five datasets with no ground truth. A line counts as anomalous if our curated per-system rules (in `configs/datasets.yaml`) grade it ERROR or worse.
- Every metric in the reports says which kind it was measured against. Silver scores are a *consistency check*, not accuracy, because the same rules also feed severity. The reports say this next to the numbers.

---

## 3. How it works: the big picture

```
          configs/datasets.yaml  (one "profile" per system: line format, timestamp, levels, rules, labels)
                    │
 raw logs ──►  [1] INGESTION agent ──►  shared schema (Parquet) + Drain3 templates + gold/silver labels
 (6 systems,       runs once per system, in parallel
  any format)               │
                            ▼
               [2] SEVERITY agent  ──►  one classifier trained across ALL systems
                   waits for every system   grades every line INFO / WARN / ERROR / CRITICAL
                            │
                            ▼
               [3] LOG ANALYSIS agent ──►  per-window metrics → 3 anomaly detectors → incidents (SEV1–SEV4)
                   once per system,           with evidence lines → early-warning signals → evaluation
                   in parallel
                            │
                            ▼
               [4] INSIGHT agent ──►  findings in plain language, HTML/Markdown reports,
                                      dashboard data, Day 2 hand-off file
```

**LangGraph** connects these agents: it decides what runs in parallel, what waits for what, and what happens when a step fails ([section 5](#5-langgraph-in-depth)).

Two design rules hold throughout:

1. **Code against the schema, not against each other.** Every agent reads and writes files in the shared format (`logpulse/schema.py`), so five people can build agents in parallel.
2. **No LLM in detection or classification.** Everything that *decides* something is statistics or ML with fixed seeds, so results can be reproduced and defended. An LLM is optional (`--llm`, a local Ollama model) and only rewords facts that were already computed.

---

## 4. Follow one log line through the pipeline

This is a real line from the BGL sample: a hardware alert.

**Raw line (as stored in the file):**
```
KERNDTLB 1118536327 2005.06.11 R30-M0-N9-C:J16-U01 2005-06-11-17.32.07.581048 R30-M0-N9-C:J16-U01 RAS KERNEL FATAL data TLB error interrupt
```

**Step 1: Ingestion** uses the BGL profile's regex to split the line into fields, then maps them onto the shared schema:

| Field | Value | Where it came from |
|---|---|---|
| `timestamp` | 2005-06-11 17:32:07.581 | 5th field, parsed with the profile's format |
| `service` / `component` | KERNEL | 8th field |
| `entity` | R30-M0-N9-C:J16-U01 | node ID; for OpenSSH this would be the attacker's IP, for OpenStack the VM instance |
| `entity_group` | R30-M0 | rack and midplane, from a regex on the node ID |
| `native_level` → `level` | FATAL → FATAL | BGL's own level, normalised to INFO/WARN/ERROR/FATAL |
| `template` | `data TLB error interrupt` | Drain3 groups lines that differ only in variables into one template |
| `label` / `label_source` / `alert_type` | 1 / gold / KERNDTLB | first column of the line |
| `raw` | the original line | kept so every finding can quote evidence |

**Step 2: Severity.** The classifier reads `KERNEL data TLB error interrupt` and outputs **CRITICAL, confidence 0.985**. Compare a line BGL *also* marks FATAL, `force load/store alignment...` (not a real alert): the classifier grades it **ERROR**. This is how 204 false FATALs get separated from 143 real alerts.

**Step 3: Log Analysis.**
- The line is counted in its 2-day window, adding to the error count, error rate and template counts.
- That window's error count is far above the previous 20 windows (robust z-score), so the **statistical detector** flags it.
- Neighbouring flagged windows merge into one **incident**. Its severity score includes "+4 highest event severity CRITICAL" and "+2 wide blast radius".
- This line becomes one of the incident's **evidence lines**.

**Step 4: Insight** writes it up: incident ID, SEV level, time range, the breakdown of why, and the evidence lines. That appears in the report, the dashboard and the Day 2 hand-off.

---

## 5. LangGraph in depth

### 5.1 What LangGraph is, in three sentences

LangGraph lets you write a workflow as a **graph**. **Nodes** are steps (here, our agents), **edges** say which step runs next, and every node reads and updates one shared **state**. On top of that it gives you parallel branches, conditional routing, saving state after each step (checkpointing) and live progress streaming.

### 5.2 Our graph

All of it is in `logpulse/graph.py`.

```mermaid
graph TD
  START --> plan
  plan -- "Send × 6 (one per system)" --> ingest
  ingest -- "fan-in: waits for all 6" --> severity
  severity -- "ok: Send × 6" --> analyze
  severity -- "failed" --> severity_fallback
  severity_fallback -- "Send × 6" --> analyze
  analyze -- "fan-in" --> insight
  insight --> END
```

| Node | Runs | Calls | Writes to state |
|---|---|---|---|
| `plan` | once | the dataset registry | the list of systems to run; unknown names go to `errors` |
| `ingest` | **6× in parallel** | `IngestionAgent` | `ingested[system]` = file path, parse stats, quality status |
| `severity` | once, after **all** ingests | `SeverityAgent` | `severity` = model path + evaluation metrics |
| `severity_fallback` | only if `severity` failed | rule-based severity | `severity = {"status": "fallback"}` |
| `analyze` | **6× in parallel** | `LogAnalysisAgent` | `analyses[system]` = result path and incident count |
| `insight` | once, after all analyses | `InsightAgent` | `insight` = report paths and key findings |

### 5.3 The shared state

```python
class Day1State(TypedDict, total=False):
    systems: list[str]                       # what to run
    source: str                              # "sample" | "full" | "auto"
    ingested: Annotated[dict, merge]         # system -> ingestion result   (merged from parallel branches)
    severity: dict                           # classifier result
    analyses: Annotated[dict, merge]         # system -> analysis result     (merged from parallel branches)
    insight: dict
    errors: Annotated[list, operator.add]    # every failure, from any node, is appended
    trace: Annotated[list, operator.add]     # every agent step: who, which system, what, how long
```

The `Annotated[..., reducer]` parts matter. Six `ingest` branches finish at the same time and each returns `{"ingested": {"bgl": ...}}`. The `merge` reducer combines them instead of letting the last one overwrite the rest. `operator.add` does the same for the `errors` and `trace` lists.

**The state holds only file paths and small JSON, never DataFrames.** That keeps checkpoints cheap, and each agent can still be run and tested on its own.

### 5.4 Parallel branches with `Send` (fan-out)

```python
def fan_out_ingest(state):
    return [Send("ingest", {"system": s, "source": state["source"]}) for s in state["systems"]]

g.add_conditional_edges("plan", fan_out_ingest, ["ingest"])
```

`Send` starts one copy of the `ingest` node per system, each with its own small input. They run in the same step, so all six systems are processed at once.

### 5.5 Waiting for all branches (fan-in)

```python
g.add_edge("ingest", "severity")
```

LangGraph runs `severity` **once**, after *every* `ingest` branch has finished. This matters because the severity classifier **learns across all six systems**. It needs all of them ingested before it can train.

### 5.6 Conditional routing and fallback

```python
def route_after_severity(state):
    if state["severity"].get("status") != "ok":
        return "severity_fallback"           # degrade, don't stop
    return fan_out_analysis(state)           # Send x 6 to "analyze"

g.add_conditional_edges("severity", route_after_severity, ["analyze", "severity_fallback"])
```

If the ML step fails (bad data, a library error), the graph doesn't crash. It routes to `severity_fallback`, which uses the rule-based level as the severity, and the analysis still runs.

### 5.7 Failure isolation

Every per-system node catches its own failure and records it instead of raising:

```python
def ingest_node(task):
    try:
        res = IngestionAgent().run(task["system"], ...)
        return {"ingested": {s: res}, "trace": [...]}
    except Exception as e:
        return {"ingested": {s: {"status": "failed"}}, "errors": [{"agent": "ingestion", "system": s, "error": repr(e)}]}
```

So one broken log source never takes down the other five. There's also a **quality gate**: if fewer than 90% of a system's lines parse, it's marked `low_quality` and reported in `errors`, which usually means its regex in the profile needs fixing.

This was tested for real during development. A bug made all six analysis branches fail. The run still completed, printed six clean error records and skipped the report step, with no crash.

### 5.8 Checkpointing and live streaming

```python
app = build_graph()                                   # compiled with a checkpointer (InMemorySaver)
cfg = {"configurable": {"thread_id": "day1"}}
for update in app.stream(initial_state, cfg, stream_mode="updates"):
    print(update)                                     # each node's result as soon as it finishes
final_state = app.get_state(cfg).values               # the saved state after the last step
```

- **Checkpointing** saves the state after every step. You can inspect what each agent produced, and swapping in a durable checkpointer (SQLite or Postgres) lets a crashed run resume.
- **Streaming** is what prints the live progress. Here is a real run:

```
planner                      plan: ingest -> severity -> analyze for bgl, openstack, linux, android, openssh, proxifier
ingestion[bgl]               2,000 lines, 105 templates, parse rate 100.0%
ingestion[openstack]         2,000 lines, 31 templates, parse rate 100.0%
...
severity                     trained on 6 systems; unseen-template accuracy 0.938, macro-F1 0.83
log_analysis[bgl]            window 2D: 40 flagged windows -> 13 incidents
log_analysis[openssh]        window 2min: 40 flagged windows -> 16 incidents
...
insight                      reports: reports/day1_report.html, ...
```

The trace is also saved to `data/processed/run_trace.json`, and the dashboard's **Agents (LangGraph)** tab shows it.

### 5.9 With and without LangGraph

`python run_day1.py --no-graph` calls the **same node functions** one after another, with no LangGraph, and produces the same outputs. This shows LangGraph adds *scheduling* (parallelism, waiting, routing, saving state), not hidden logic. If the orchestrator ever broke, every agent would still run.

### 5.10 How Day 2 plugs in

Day 2's agents become new nodes on the same state, with no rewrite:

```python
g.add_node("correlate", correlate_node)   # root cause across services, reads windows.parquet + incidents
g.add_node("predict",   predict_node)     # time-to-failure, uses the early signals as features
g.add_node("advise",    advise_node)      # LLM advisor: explains + recommends, cites evidence lines
g.add_edge("analyze", "correlate")
g.add_edge("correlate", "predict")
g.add_edge("predict", "advise")
g.add_edge("advise", "insight")
```

The advisor can also be a **loop**: answer, check that every claim cites a real log line, and re-query if not. LangGraph supports cycles natively, which is one reason we picked it over a linear pipeline.

### 5.11 Why LangGraph, in short

| Need in this problem | What LangGraph gives |
|---|---|
| Analyse N systems, then learn across all of them | `Send` fan-out plus fan-in |
| A monitoring tool must be reproducible | An explicit graph with deterministic nodes; the LLM is never in the decision path |
| One bad log source mustn't kill the run | Per-branch isolation and an `errors` list in the state |
| The ML step can fail | Conditional edge to a fallback |
| Inspect, debug and resume runs | Checkpointer with `thread_id` |
| Day 2 adds agents and an advisor loop | New nodes and edges, cycles supported |
| Bosch's stretch goal | "Use of LLM/Agentic frameworks (LangGraph / CrewAI / etc.)" |

Conversation-style frameworks (CrewAI, AutoGen) let agents decide the next step in free text. That suits brainstorming, but monitoring needs a run that's the same every time.

**"But big services that use LangGraph still crash."** LangGraph orchestrates *our analysis agents*. It doesn't sit in the request path of the systems we monitor, and it doesn't make any system immune to failure; neither does Kubernetes or Python. A framework existing next to an outage says nothing about the framework. Outages come from capacity, bad deploys and dependencies, and **catching them early from logs is the point of LogPulse.** We also couldn't verify the specific Outlook claim, so don't repeat it as fact. The full defense, with a risk-by-risk table, is in **[docs/LANGGRAPH.md](docs/LANGGRAPH.md)**.

---

## 6. The agents in detail

### 6.1 Ingestion agent (`ingest.py`, `templates.py`, `registry.py`)

One generic adapter handles every system. Everything specific to a system lives in its **profile** in `configs/datasets.yaml`:

- **`line_regex`** splits a raw line into named fields, and must capture `content` (the message). Lines that don't match, such as stack-trace continuation lines, inherit the previous line's fields.
- **`timestamp`** builds a datetime from the fields. Linux, OpenSSH, Android and Proxifier logs **have no year**, so the profile sets `assumed_year`. If time jumps backwards by more than 30 days, the year rolls over: Proxifier's two captures run from Oct 2016 to Jul 2017.
- **Levels** are normalised to INFO, WARN, ERROR or FATAL with `level_map`. For example, BGL's `SEVERE` becomes ERROR and `FAILURE` becomes FATAL, and Android's `W`/`E` become WARN/ERROR.
- **`severity_rules`** are ordered regex → level rules on the message. Logs without levels (Linux, OpenSSH, Proxifier) get their level this way. The final level is the maximum of the native level and the rule.
- **`entity`** is what you'd group by: BGL node, OpenStack VM instance or request, attacker IP, Android process ID, Proxifier target host.
- **`latency_regex`** pulls response times, e.g. OpenStack's `time: 0.2477` becomes 247.7 ms.
- **`labels`** comes in three kinds: `gold` (a column in the line), `instance_list` (OpenStack's full-data label file) or `none` (silver labels).

**Templates (Drain3).** Variables are masked first: UUIDs, request IDs, IPs, hex values, paths and numbers. So `Failed password for root from 1.2.3.4 port 5555` and the same message from `5.6.7.8 port 22` become one template, `Failed password for <*> from <IP> port <NUM> ssh2`. The parser does two passes: it learns clusters online, then gives every line its cluster's final template. **Across the six samples, 12,000 lines collapse into 456 templates.**

Output: `data/processed/<system>/logs.parquet` in the shared schema, plus `ingest_stats.json`.

### 6.2 Severity agent (`severity.py`): the core

**The problem.** Systems disagree completely on levels:
- **BGL marks 347 of 2,000 lines FATAL, but only 143 are real alerts. 59% of FATALs are noise.**
- Linux, OpenSSH and Proxifier have no levels at all.

So the raw level can't be used as severity. We classify severity **from the message itself**, onto one scale for every system.

| Class | Meaning | Example |
|---|---|---|
| INFO | normal operation | `session opened for user root` |
| WARN | degraded or suspicious, no failure yet | `Failed password for root from <IP>` |
| ERROR | an operation failed | `Could not connect through proxy` |
| CRITICAL | component or node failure, needs action now | `data TLB error interrupt`, `Out of memory: Killed process` |

**How the classifier works:**
- **Input text:** `component + template`, e.g. `KERNEL data TLB error interrupt`. **The level field is deliberately not an input**, so the model also works on systems without levels.
- **Features:** TF-IDF on words and word pairs, TF-IDF on character n-grams (3–5 characters, so "fail", "failed" and "failure" look alike), and template rarity.
- **Model:** class-balanced logistic regression. It's fast, its decisions can be explained (the dashboard shows which words drove a prediction), and it trains in about 3 seconds.
- **Training targets:**
  - **BGL (gold):** a real alert → CRITICAL; any other line → its level, capped at ERROR. This teaches the model that most "FATAL" lines aren't critical.
  - **Other systems (weak):** normalised level combined with the curated rules.
  - **67 generic ops examples** (`configs/severity_seed.yaml`), e.g. "No space left on device" → CRITICAL and "connection refused" → ERROR. The 2k samples never mention disk-full or out-of-memory, so this gives the model failure vocabulary for a system it has never seen.
- **One target per template:** the majority severity of its lines. Drain3 masks the status code, so `status: 200` and `status: 404` share a template. A **per-line rule floor** then raises individual lines (404 → at least WARN, 5xx → at least ERROR). Final class = max(model, rule floor).

**Incident severity (SEV1–SEV4)** is a transparent points score. Every incident shows its breakdown:

| Signal | Points |
|---|---|
| Highest event severity in the incident | CRITICAL +4, ERROR +2, WARN +1 |
| 10 or more critical events | +1 |
| Blast radius: 20+ entities or 3+ services / 5+ entities or 2+ services | +2 / +1 |
| Detectors agreeing (2 or 3 of 3) | +1 / +2 |
| A message type never seen before | +1 |
| Lasted 3 or more windows | +1 |
| p95 latency more than 2× baseline | +1 |
| Recurring at the same hour on 3+ days (expected, e.g. a scheduled job) | −3 |
| **SEV1** 8+ points (act now) · **SEV2** 5–7 · **SEV3** 3–4 · **SEV4** ≤2 (monitor) | |

**Ground-truth labels are never used in this score.** At runtime there are none, and a test checks this.

### 6.3 Log Analysis agent (`metrics.py`, `detectors.py`, `incidents.py`, `signals.py`, `evaluate.py`, `explore.py`)

**Window size is picked automatically.** The span of real activity (long silent gaps removed) is divided so there are about 120 windows: 10 s for the 15-minute OpenStack sample, 2 days for 7 months of BGL. You can set a fixed size in the profile, e.g. `window: 1min` for full data.

**Metrics per window**, for the whole system and per service: log volume, WARN count, ERROR+ count, error rate, distinct templates, **new** templates (never seen before), distinct entities, and p50/p95/max latency.

**Three detectors.** A window is flagged if at least one fires; the incident's SEV level rises with how many agree.

| Detector | What it catches | How |
|---|---|---|
| **Statistical** | spikes or drops in errors, warnings, volume, new templates, latency | Robust z-score against the **previous 20 windows only** (median and MAD), so it never peeks at the future and could run live. Threshold 3.5 |
| **Isolation Forest** | unusual *mixes* of events, even when no single number spikes | 300 trees on each window's template counts plus metrics; about 5% of windows flagged |
| **Novelty** | a WARN-or-worse message type never seen before | first appearance after the first 20% of the timeline |

**From windows to incidents.**
- Flagged windows next to each other merge into one incident.
- **Alert storms** (20+ lines, 10+ lines per distinct message) collapse into a single incident.
- **Evidence** is the highest-scoring line of each distinct template, so you read 5 lines, not 5,000.
- **Normal vs real anomaly:** if the dominant message spikes at the same hour on 3 or more days, the incident is marked `recurring` and downgraded.

**Early-warning signals.**
- A *failure onset* is the first anomalous line after a quiet period: gold labels for BGL, silver for the others.
- For each onset, we look back 5 windows and ask two questions:
  - **Which templates appear here much more often than in a random interval of the same length?** We report lift, support (how many failures each one preceded) and median lead time, with an example pair of precursor and failure lines.
  - **Which metrics are higher before failures than in normal windows?** For example: "warnings are 3.8× normal before BGL failures".

**Evaluation** works at three levels:
- **Line:** average precision of the line score vs labels, against the "level = FATAL" baseline. It uses **out-of-fold** severity, so a line is never scored by a model that saw its own label.
- **Window:** precision, recall and F1 per detector.
- **Onset:** what share of failures were flagged, and how many *before* they happened.

### 6.4 Insight agent (`insights.py`, `report.py`)

- **Builds plain-language facts** from the computed numbers only, e.g. "85.7% of failure onsets flagged, 71.4% before onset".
- **Writes the reports and the hand-off:** `reports/day1_report.html`, `reports/<system>/report.md` and `data/processed/day2_handoff.json` (file paths, top incidents, precursor templates and elevated metrics for the Correlation and Prediction agents).
- **Optional LLM:** `--llm` with a local Ollama model rewrites the facts as a short briefing. It's instructed to keep every number and add nothing, and if Ollama isn't running, the deterministic text is used.

---

## 7. Results

All results come from the 2k samples in the Loghub repo.

**Severity classification**

| Evaluation | Result |
|---|---|
| Message types the model never saw (grouped 5-fold CV, 6 systems) | **accuracy 0.938, macro-F1 0.83** (F1: INFO 0.97, WARN 0.87, ERROR 0.63, CRITICAL 0.85) |
| BGL real alerts, unseen templates: classifier = CRITICAL | **precision 0.84, recall 0.87, F1 0.854** |
| BGL baseline: native level = FATAL | precision 0.41, recall 1.00, F1 0.584, with **204 false FATALs** |
| A whole system the model has never seen (leave-one-system-out) | accuracy 0.78–0.98, macro-F1 0.26–0.60; this is the hardest setting, and the seed knowledge carries most of it |

**Detection and early warning**

| System | Window | Incidents | Highlights |
|---|---|---|---|
| BGL | 2 days | 13 (6 SEV1) | 6 of 7 failure onsets flagged, 5 *before* the onset; error and warning counts run 4.1× and 3.8× normal before failures |
| OpenSSH | 2 min | 16 | 7 of 8 onsets flagged, median 7 min early; volume 5.4× and warnings 5× normal before break-in errors |
| OpenStack | 10 s | 7 | p95 latency spike to 608 ms vs a 327 ms baseline, flagged by two detectors |
| Linux | 12 h | 11 | bursts of auth failures from single IPs; one kernel failure flagged |
| Android | 1 s | 12 | error-rate spikes around process crashes ("has died", "Scheduling restart of crashed service") |
| Proxifier | 15 min | 13 | proxy-connection error bursts (`Could not connect to proxy`) |

---

## 8. Presenting Milestone 1 on its own

**What the slide asks for in Milestone 1 (Setup & Exploration):** load and explore the dataset, understand the log format and structure, and identify key services, events and metrics. The checkpoint question is *"Show us how you explored the logs, what key patterns you found, and what early signals indicate risk."*

Milestone 1 is about **understanding the data**, not detecting anything yet. Tell it as four beats in about 3 minutes, then hand over to Milestone 2.

### Beat 1: What we loaded, and why these datasets (30 s)

> "Loghub has 19 datasets in 6 system categories. We picked the most suitable one from each, so our pipeline is tested on six completely different kinds of system: a supercomputer (BGL), a cloud platform (OpenStack), an operating system (Linux), a phone (Android), an internet-facing server (OpenSSH) and a desktop app (Proxifier). That's 12,000 lines in total."

> "Only BGL has real anomaly labels in the samples. For the other five we built *silver* labels from curated rules, and we always say which kind a number was measured against."

**Show:** the dataset table (report → "Datasets: one per system category", or the dashboard **Overview**).

### Beat 2: How we understood the format and structure (45 s)

Put three raw lines next to each other to show how different the formats are:

```
BGL       - 1117838570 2005.06.03 R02-M1-N0-C:J12-U11 2005-06-03-15.42.50.675872 ... RAS KERNEL INFO instruction cache parity error corrected
OpenSSH   Dec 10 06:55:46 LabSZ sshd[24200]: Invalid user webmaster from 173.234.31.186
OpenStack nova-api.log... 2017-05-16 00:00:00.008 25746 INFO nova.osapi_compute.wsgi.server [req-...] ... status: 200 len: 1893 time: 0.2477829
```

> "Every system writes logs differently, so we wrote one small **profile** per system, a regex plus a few settings, and one generic parser turns all of them into the **same 19-column schema**: timestamp, service, entity, level, template, latency, label and the raw line kept as evidence."

> "**100% of the 12,000 lines parsed.** Then Drain3 turned them into **456 event templates**. For example, 383 different 'Failed password' lines become one template. That's what makes the logs countable."

> "Along the way we handled real-world mess: four of the six formats have **no year** in the timestamp, three have **no log level at all**, and Proxifier is two separate captures nine months apart."

**Show:** dashboard **Explore a system** → "Top templates".

### Beat 3: Key services, events and metrics: one finding per system (75 s)

Pick 3 or 4 of these. All the numbers come from the actual run.

| System | What we found while exploring |
|---|---|
| **BGL** | 5 subsystems; KERNEL writes 91% of lines. 12 alert types, led by `KERNDTLB` (60) and `KERNSTOR` (30). **One node, `R30-M0-N9-C:J16-U01`, produced all 60 data-TLB alerts, and its rack R30-M0 holds 61 of the 143 alerts.** That's a hardware hotspot |
| **BGL** | **The level field lies: 347 lines say FATAL, but only 143 are real alerts. 204 of them (59%) are noise.** This is the finding that motivates our severity classifier |
| **OpenStack** | 3 services: nova-api 53%, nova-compute 47%, nova-scheduler 7 lines. 1,017 API calls with latency **p50 259 ms, p95 384 ms, max 712 ms**: that's the normal baseline for spotting latency spikes. One long-running nova-compute housekeeping request (image cache and resource tracker) accounts for 398 lines |
| **OpenSSH** | The whole 4-hour sample is an **attack**: 72% of lines are WARN (failed or invalid logins). **One IP (183.62.140.253) sent 867 lines, 43% of all traffic**; another (187.141.143.180) triggered 80 "POSSIBLE BREAK-IN ATTEMPT" errors |
| **Linux** | 30 services, mostly ftpd (916) and sshd (677). 540 lines are warnings, almost all authentication failures, and one IP (150.183.249.110) sent 80 failed logins |
| **Android** | 19 framework components over 2.5 minutes; 169 warnings and 5 errors, including a process crash and restart (`has died`, `Scheduling restart of crashed service`) |
| **Proxifier** | 31 applications, chrome.exe 76% of lines; 66 connection errors (`Could not connect to proxy`), concentrated on a few hosts (bolt.dropbox.com, mtalk.google.com) |

**Metrics we track for each one:** log volume, error and warning counts, error rate, new message types, distinct entities, and latency (OpenStack). These are computed per time window and per service.

**Show:** dashboard **Explore a system** for BGL: the timeline, the "Hotspots" table with R30-M0 at the top, and the OpenStack latency chart.

### Beat 4: What this tells us about risk, as a bridge to Milestone 2 (30 s)

> "Exploring the data told us three things.
> One, **levels can't be trusted.** BGL's FATAL is 59% noise, and half our systems have no level at all. So we built a severity classifier that reads the message.
> Two, **problems cluster**: on one node, one rack, one IP. So we group by entity.
> Three, **warnings rise before failures.** In BGL, warning counts are about 4× normal in the windows before an alert. That's the early signal our anomaly agent and Day 2's prediction build on."

### Questions judges are likely to ask

| Question | Answer |
|---|---|
| "Why not just use the log level?" | BGL: 347 FATAL lines, only 143 real alerts. Linux, OpenSSH and Proxifier have no level. Our classifier finds BGL alerts with F1 0.85; "FATAL" scores 0.58 |
| "Most datasets have no labels. How do you know you're right?" | BGL has real labels, so we report real precision and recall there. For the others we use silver labels and call them a consistency check, not accuracy |
| "Will this work on *your* (Bosch's) logs?" | Yes, if we add one profile to `configs/datasets.yaml` (a regex and a few settings, about 15 lines, no code). The severity model already knows generic failure vocabulary |
| "Why only 2,000 lines?" | Those are the samples in the repo. The pipeline is chunked and already handles the full sets: `python scripts/download_full.py`. Full BGL is 4.7M lines and gives minute-level windows |
| "Why Drain3?" | It's an online parser (it learns templates as lines stream in), widely used in log research, and fast. Masking IPs, UUIDs and numbers first keeps the number of templates small |

**Do:** lead with the FATAL finding; it's concrete, surprising and backed by labels.
**Don't:** claim accuracy on the silver-labelled systems, or present BGL lead times measured in days as real early warning. They're an artifact of the sparse sample (2-day windows).

---

## 9. Output files

| File | What's in it | Used by |
|---|---|---|
| `data/processed/<sys>/logs.parquet` | Parsed logs in the shared schema | Severity agent |
| `data/processed/<sys>/logs_scored.parquet` | The same, plus `sev_class`, `sev_conf` and `sev_expected` | Analysis, dashboard, Day 2 |
| `data/processed/<sys>/metrics.parquet` | Per-window metrics (system and per service) | Day 2 prediction |
| `data/processed/<sys>/windows.parquet` | Per-window detector scores, flags and reasons | Dashboard, Day 2 correlation |
| `data/processed/<sys>/analysis.json` | Exploration, incidents with evidence, early signals, evaluation, summary | Dashboard, reports |
| `data/processed/severity_eval.json` | All classifier evaluation numbers | Report, dashboard |
| `data/processed/day2_handoff.json` | Paths, top incidents, precursor templates and elevated metrics per system | Day 2 agents |
| `data/processed/run_trace.json` | The LangGraph run trace and any errors | Dashboard **Agents** tab |
| `models/severity.joblib` | The trained severity classifier | Dashboard "try a message", Day 2 advisor |
| `reports/day1_report.html` | Self-contained checkpoint report | Presenting |
| `reports/<sys>/report.md`, `timeline.png` | Detailed report per system | Team |

---

## 10. Adding a new system

Add a profile to `configs/datasets.yaml`. No new code is needed. For example, if Bosch hands over an application log like `2024-03-01 12:00:01,123 ERROR [OrderService] Payment timeout for order 991`:

```yaml
  bosch_app:
    name: Bosch order service
    category: Server applications
    why: Provided by Bosch on the day
    sample_path: data/raw/bosch/app.log
    line_regex: '^(?P<date>\d{4}-\d{2}-\d{2}) (?P<time>\d{2}:\d{2}:\d{2}),\d+ (?P<level>[A-Z]+) \[(?P<component>[^\]]+)\] (?P<content>.*)$'
    timestamp: {template: '{date} {time}', format: '%Y-%m-%d %H:%M:%S'}
    level_field: level
    level_map: {DEBUG: INFO, INFO: INFO, WARN: WARN, ERROR: ERROR, FATAL: FATAL}
    severity_rules: [['timeout|refused', ERROR]]
    component_field: component
    service: {field: component}
    entity: ['order (\d+)']
    labels: {type: none}
```

Then run `python run_day1.py --systems bosch_app` (or all systems). Check the parse rate in the output; if it's under 90%, the run flags the regex.

---

## 11. Limits

Say these out loud; judges respect it.

- **The repo samples are tiny.** BGL's 2,000 lines are spread thinly over 7 months, so the automatic window is 2 days and lead times come out in days. **The full BGL (4.7M lines) gives minute-level windows and real early warning.**
- **Silver labels share their source with the severity rules**, so silver-label scores are consistency checks.
- **The OpenStack sample covers 15 minutes and has no failures.** Its gold labels come only with the full download (`anomaly_labels.txt`).
- **Window-level detection on BGL (F1 0.47) is weaker than event-level severity (F1 0.85)**, because the sample is too sparse for time-series methods.
- **Classifying a system the model has never seen** is the hardest case (macro-F1 0.26–0.60). Adding a few rules to that system's profile fixes most of it.

---

## 12. Team split and project layout

| Person | Owns |
|---|---|
| P1 | Ingestion: profiles, schema, full-data downloads |
| P2 | Severity classifier: seed knowledge, rules, evaluation |
| P3 | Log Analysis: detectors, incidents, early signals (then Day 2 Prediction) |
| P4 | LangGraph graph (then the Day 2 Correlation and Advisor nodes) |
| P5 | Dashboard, Docker, report and the 5-minute demo |

```
configs/
  datasets.yaml          one profile per system (format, timestamp, levels, rules, labels)
  severity_seed.yaml     generic ops knowledge for the severity classifier
logpulse/
  graph.py               LangGraph orchestration (state, nodes, Send, fan-in, fallback, checkpointing)
  agents.py              IngestionAgent, SeverityAgent, LogAnalysisAgent, InsightAgent
  schema.py              the shared schema every agent reads and writes
  registry.py            loads the profiles
  ingest.py              generic profile-driven parser
  templates.py           Drain3 template mining with masking
  severity.py            event severity classifier + incident SEV scoring
  metrics.py             window choice + per-window metrics
  detectors.py           statistical, Isolation Forest and novelty detectors; recurring check
  incidents.py           windows → incidents with evidence
  signals.py             early-warning precursors and hotspots
  evaluate.py            line, window and onset evaluation
  explore.py             Milestone 1 exploration summary
  insights.py            plain-language facts (+ optional Ollama)
  report.py              charts, Markdown and HTML reports
run_day1.py              CLI entry point (LangGraph run, --no-graph, --graph)
app.py                   Streamlit dashboard
scripts/download_full.py full Loghub datasets from Zenodo
tests/                   16 tests
docs/LANGGRAPH.md        why LangGraph + defense
data/raw/loghub/         cloned repo (2k samples)      data/processed/  outputs
models/                  trained classifier             reports/         reports + charts
```
