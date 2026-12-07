# Why LogPulse uses LangGraph, and how

## 1. What LangGraph does in our system

LogPulse is a team of agents. Each one does a single job and hands its result to the next:

| Agent | Job | Uses an LLM? |
|---|---|---|
| **Ingestion** | Turns raw lines into the shared schema, extracts Drain3 templates and attaches gold or silver labels | No |
| **Severity** | Trains one classifier across all systems and grades every event INFO, WARN, ERROR or CRITICAL | No |
| **Log Analysis** | Computes metrics, runs the three anomaly detectors, builds incidents (SEV1–SEV4) and finds early-warning signals | No |
| **Insight** | Writes findings, reports and the Day 2 hand-off | Optional: only rewords facts it is given |
| *Day 2:* Correlation, Prediction, Advisor | Root cause, time to failure, recommended fixes | Advisor only |

LangGraph is the **orchestrator**: a `StateGraph` (`logpulse/graph.py`) that decides what runs, in what order, in parallel or not, and what happens when something fails.

```mermaid
graph TD
  START --> plan
  plan -- "Send x N (one per system)" --> ingest
  ingest -- "fan-in: waits for all" --> severity
  severity -- ok: Send x N --> analyze
  severity -- failed --> severity_fallback
  severity_fallback -- Send x N --> analyze
  analyze -- fan-in --> insight
  insight --> END
```

The LangGraph features we rely on:

| LangGraph feature | Where we use it | What it gives us |
|---|---|---|
| `StateGraph` with typed state + reducers | `Day1State` merges per-system results (`ingested`, `analyses`) and appends `errors` and `trace` | Every agent reads and writes one shared state, so agents never call each other directly |
| `Send` (map-reduce) | `plan → ingest × 6` and `severity → analyze × 6` | All six systems are processed in parallel |
| Fan-in edge | `ingest → severity` | The severity model waits until **every** system is ingested, because it learns across systems |
| Conditional edges | `severity → analyze` or `severity_fallback` | If the classifier fails, the run switches to rule-based severity instead of stopping |
| Checkpointer (`InMemorySaver`, `thread_id`) | `run_day1()` | State is saved after every step, so you can inspect it, replay it or resume from the last good step |
| Streaming (`stream_mode="updates"`) | `run_day1.py` and the dashboard's Agents tab | Live progress shows which agent is doing what and how long it took |
| `RetryPolicy` and `timeout` on nodes | Available for Day 2's LLM and advisor calls | Flaky external calls retry with backoff instead of failing the run |

## 2. Why LangGraph and not a plain script, CrewAI or AutoGen

1. **The problem is a workflow, not a chat.** Our pipeline is a fixed flow with known branches: ingest, then classify, then detect, then correlate, predict and advise. LangGraph models that as an explicit, inspectable graph. Conversation-first frameworks (CrewAI, AutoGen) let agents decide the next step in free text, which is non-deterministic. That's a bad fit for monitoring, where a run must be reproducible.
2. **Determinism where it matters.** Detection and classification are plain Python and ML nodes. LangGraph doesn't force an LLM into every step, so the LLM touches only the explanation layer.
3. **Parallel and cross-system work is built in.** `Send` plus fan-in is the exact shape of "analyse N systems, then learn across all of them". A script would need hand-written thread pools and barriers.
4. **Failure handling is part of the design.** Isolated branches, conditional fallback routes, retries and checkpoints are graph features, not ad-hoc `try/except` scattered through a script.
5. **Day 2 adds nodes, not a rewrite.** Correlation, Prediction and Advisor become new nodes that read the same state. The Advisor can also be a conditional loop (answer, check the evidence, re-query), which LangGraph supports natively through cycles.
6. **Bosch's slide names it.** "Use of LLM/Agentic frameworks (LangGraph / CrewAI / etc.)" is a stretch goal.

## 3. "Microsoft Outlook used LangGraph and its servers still crashed": our answer

**First, the premise.** We couldn't verify that Outlook's production service runs on LangGraph, or that LangGraph caused an Outlook outage. Don't repeat the claim as fact. If a judge raises it, answer the argument behind it, which doesn't depend on whether the claim is true:

> "LangGraph orchestrates *our analysis agents*. It doesn't sit in the request path of the systems we monitor, and it doesn't make any system immune to failure. Neither does Kubernetes, Kafka or Python. A framework existing next to an outage says nothing about the framework. Outages come from infrastructure: capacity, bad deploys, dependency failures, config changes. **Detecting those outages early from logs is exactly what LogPulse is for.**"

Then back it up with how we designed against our own failure modes:

| Risk | What we did |
|---|---|
| The orchestrator becomes a single point of failure | It isn't one. Every agent is a plain Python class with its own file inputs and outputs (`logpulse/agents.py`). `python run_day1.py --no-graph` runs the same agents in sequence without LangGraph and produces the same results. LangGraph adds scheduling, not hidden logic |
| One bad log source takes down the run | Each per-system branch catches its own failure, records it in `errors` and the other systems finish. We saw this happen during development: a bug in all six analysis branches produced six clean error records, and the run still completed |
| The ML step fails | A conditional edge routes to `severity_fallback` (rule-based severity), so the pipeline degrades instead of stopping |
| The LLM hallucinates or goes down | No LLM in detection or classification. The Insight agent's LLM only rewords computed facts, with a deterministic fallback. It works fully offline |
| A crash mid-run loses work | The checkpointer saves state after each step, and state holds only file paths and small JSON, so it's cheap to persist and resume |
| Results can't be reproduced | Fixed seeds, no LLM in the decision path, and every incident carries its evidence lines and a points breakdown |
| Latency or overload | This is a batch/near-real-time analysis pipeline, not the production request path. It runs beside the monitored system and can't slow it down |

**One-line version for the presentation:**
"LangGraph is our *conductor*, not our *engine*. The detection and severity logic is deterministic ML that runs with or without it. LangGraph gives us parallelism, isolation, fallbacks and checkpoints, and if the conductor ever stops, every agent still runs on its own. Outages like the one you mention are the reason this product exists."

## 4. How to see it running

```powershell
python run_day1.py --graph     # print the graph (Mermaid)
python run_day1.py             # run it; each agent step is streamed live
streamlit run app.py           # Agents (LangGraph) tab shows the graph + last run trace
```
