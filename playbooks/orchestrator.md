# Playbook: Orchestrator (Agent 0)

## Purpose
Run the agents in dependency order for one dataset and check every hand-off between them. Retry only errors that can pass on their own, and never let an agent read files an older run left behind. Keep an audit trail of every step. Then publish the results for the dashboard and the web UI, and hand an LLM one file with everything it needs to reason about the run.

## When to use
Whenever the agents' outputs need refreshing: after new logs, a changed setting or a changed agent. One command replaces running the four agents, `integration.publish` and `integration.reports` by hand.

```powershell
python -m backend.orchestration.orchestrator openstack bgl
```

```powershell
python -m backend.orchestration.orchestrator bgl --from recommendation
```

`--from <step>` reuses the outputs of the steps before it, after checking them. `--no-publish` runs the agents only. `--tests` also runs each agent's unit tests for the web reports.

## Inputs
| Input | Source |
|---|---|
| events | `events_bgl.parquet` / `events.parquet` (read by Log Analysis) |
| agent settings | `configs/*.yaml` (read by each agent; the orchestrator changes none of them) |
| pipeline | `STEPS` in `backend/orchestration/orchestrator.py`: each step's dependencies, output files and schema tables |

## Steps
1. Build one LangGraph graph per dataset: `log_analysis -> correlation -> prediction -> recommendation -> publish -> reports -> context`. Without `langgraph`, a plain loop runs the same steps in the same order.
2. For each step, check that every step it needs succeeded in this run (`ok`), or was `reused` with `--from`.
3. Run the agent through its own `run(state)` node. Log Analysis runs through its publish adapter, so `publish` does not run it again.
4. Check the contract. Every declared output exists, was rewritten by this run, and passes `schema.validate`:
   - Log Analysis: `windows`, `anomalies`, `summary.json`.
   - Correlation: `rca`, `rca_report.json`.
   - Prediction: `prediction_report.json`, plus `predictions` when it trained.
   - Recommendation: `recommendations`, `recommendation_report.json`.
5. Check the hand-offs:
   - every `anomaly_id` in `rca.anomaly_ids` exists in `anomalies`;
   - every anomaly a recommendation answers exists in `anomalies`;
   - every `incident_id` it links exists in `rca`.
6. Copy each agent's own definition-of-done summary into the step's record. If Correlation, Prediction or Recommendation passed, save its part of the LLM context to `data/processed/<ds>/last_good/<agent>.json`: its report summary, top findings, and the event and anomaly ids they cite.
7. **LLM context** (`backend/orchestration/llm_context.py`). Write `llm_context.json` (data) and `llm_context.md` (prompt-ready) to `data/processed/<ds>/`, and to `data/published/<ds>/` when the run published. The final graph state carries the same context under `results["context"]`. The file contains:
   - instructions for the model: answer only from the context, cite ids, and treat causes and risks as candidates;
   - the dataset;
   - this run's steps and status;
   - how the ids link;
   - per agent: its role, headline numbers, held-out tests against baselines, checks and definition-of-done items that did not pass, and caveats;
   - the top 12 anomalies, incidents with root-cause candidates, High risks and actions;
   - the log lines they cite;
   - `fallbacks`: which agents did not succeed in this run, and whether their findings come from their last good run.
8. Write `data/processed/<ds>/orchestrator_run.json` after every step, so a crash still leaves the trail. At the end, add the orchestrator's own definition of done and append one line to `data/processed/orchestrator_runs.jsonl`.

## Decisions
- If a step it needs did not succeed, then the step is **skipped**, not run. Its upstream failed, so running it would read an older run's files.
- Recommendation needs Correlation **and** Prediction, not just Log Analysis. It reads `rca.parquet` and `predictions.parquet` whenever they exist, so they must come from this run.
- If the error is transient (`PermissionError`, `TimeoutError`, `BlockingIOError`, `InterruptedError`, connection errors), then retry once after 2 s. If it still fails, **escalate**.
- If the error is anything else, then do not retry; **escalate** at once. A code or data error gives the same result the second time.
- The orchestrator never changes data, settings or thresholds to make a step pass. Recovery is a retry, or nothing.
- If an output is missing, stale, fails the schema or cites ids its upstream does not have, then the step is **failed**, even though the agent itself finished.
- If an agent's own definition of done has a Fail, then it is a **warning** in the trail, and the pipeline goes on. The playbooks say a Fail is reported, never hidden, and it is not a crash.
- If Prediction has no incidents to learn from (`SKIPPED`) or cannot train, then it is still `ok`. Recommendation's own gate ignores its predictions.
- If Correlation, Prediction or Recommendation did not succeed in this run, then the LLM context never reads the files this run left for it: they may be missing, half-written or older. Instead:
  - if it passed in an earlier run, its findings and test results come from `last_good/<agent>.json`, labelled with that run's id and time (`FROM AN EARLIER RUN` in the markdown), and with how many of the anomaly ids they cite still exist in this run's anomalies;
  - if it never passed, its findings are left out.
  Its status this run always shows, and the `context` step lists each fallback as a warning. The pipeline itself never uses the saved output: a downstream agent is still skipped.
- If saving the last good output fails, then the agent stays `ok` with a warning. Only a later fallback is lost.
- The LLM context leaves out label columns (`f_*`), as the dashboard does. Whether alerts were real is only in each agent's test results.
- If Log Analysis fails, then the run is `failed`. If any other step fails or is skipped, then it is `partial`. Otherwise it is `ok`.

## Definition of done
Checked by `definition_of_done()` in `backend/orchestration/orchestrator.py`. Results go to `orchestrator_run.json` → `definition_of_done`.

| Check | Evidence |
|---|---|
| agents ran in dependency order | step order; each step starts after the steps it needs finished |
| no agent ran after its upstream failed | skipped steps; steps that ran anyway |
| every agent's outputs are fresh and pass `schema.validate` | problems per step, rows checked |
| hand-offs: ids cited from an upstream agent exist there | missing ids per hand-off |
| retried only transient errors, at most 2 attempts | retries per step and their error types |
| every failure is recorded with its error and recovery decision | failed steps |
| every agent wrote its definition-of-done checks | missing reports; the agents' Fail counts |
| wrote the LLM context | `context` status, its size in tokens, and which agents came from their last good run or were left out |
| published for the dashboard and the web UI | `publish` and `reports` status (Unverified with `--no-publish`) |

## Edge cases
- **BGL memory**: each agent loads about 3 GB, so Correlation and Prediction run one after the other, not in parallel.
- **Zero anomalies**: Log Analysis does not rewrite `anomalies.parquet` when it finds none. An older file is then stale, and the step fails the contract instead of passing on old anomalies.
- **`reports` step**: it builds the orchestrator's own web page, so that page shows the run while `reports` is still running. The run's final status is in `orchestrator_runs.jsonl`.
- **Fallback after Log Analysis changed**: the saved findings cite the anomaly ids of their own run. If this run's anomalies differ (new data or new settings), `anomaly_ids_still_present` shows it, for example `0 of 12`, and the model should treat those findings as out of date.
- **`--from` after Log Analysis**: `publish` republishes the Day 2 agents only, because rerunning Log Analysis just to publish it would take about 2 minutes on BGL.
