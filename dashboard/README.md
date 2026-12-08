# LogPulse dashboard

A Streamlit app over the Log Analysis Agent's results for BGL and OpenStack. It reads only the
small published files in `data/published/`, so it runs on Streamlit Community Cloud with no
backend, no database and no copy of the full logs.

| Page | What it shows |
|---|---|
| Overview | Activity over the whole record; typical load and latency; how windows narrow down to anomalies; detection against the labels, with precision per severity and per window; the Agent's early-warning verdict; lines by level and service; latest anomalies; new message types; VM lifecycles (OpenStack) |
| Log explorer | Search and filter the published log lines; surrounding lines, related lines, which anomalies cite a line |
| Anomalies | Every anomaly with its statistics, which labelled incident it came before (if any), the baseline it broke (median of the previous windows, or the Agent's own mean and mean + 3 std when it publishes them), severity points and evidence lines |
| Incidents | Labelled incidents (ground truth): caught early, on time or missed, against the chance rate; the Agent's early warnings (precursor or earlier failure) and what tends to come before failures |
| Investigation | One anomaly worked through: evidence, signals, what came before, severity, blast radius, ground truth, export to Markdown |
| Root causes | The Correlation agent's incidents: ranked causes with their four factors, timeline, evidence lines, accuracy against chance, and its definition-of-done checks |
| Risk forecast | The Prediction agent's Medium and High risk windows, its test score against chance and the component base rate, and whether Recommendation uses it |
| Recommended actions | The Recommendation agent's ranked actions with target, confidence, recovery time, approval, reason and evidence; accuracy against baselines |

Nothing on these pages is mock data. Where a stage has not produced output (a conversational Agent,
or an agent that has not been run), the page says that instead of filling the space.

## Run locally

From the repository root:

```powershell
pip install -r dashboard/requirements.txt
```

```powershell
streamlit run dashboard/streamlit_app.py
```

## Refresh the data after the Agent changes

The Agent needs the processed event files (`data/processed/<dataset>/events.parquet`, built by the
pipeline from the raw logs, not committed). Then:

```powershell
python -m integration.publish
```

`integration.publish` also publishes the Day 2 agents' outputs (root causes, risk forecast, actions) when they
exist in `data/processed/`. After rerunning only those agents, this is enough (seconds, no Agent 1 rerun):

```powershell
python -m integration.publish_agents
```

```powershell
python -m pytest -q tests/test_dashboard_integration.py
```

BGL takes about 6 minutes, OpenStack a few seconds. Commit the changed files under
`data/published/`. The dashboard picks them up on its next start (or press `C` then `R` in the
app to clear the cache).

## Deploy on Streamlit Community Cloud

1. Push the branch to GitHub (you run the push yourself).
2. On share.streamlit.io choose **Create app**, then the repository and branch.
3. Main file path: `dashboard/streamlit_app.py`.
4. Advanced settings: Python 3.12 or 3.13. Secrets: none are needed.
5. Deploy. Cloud installs `dashboard/requirements.txt` (it uses the requirements file next to the
   main file before the root one), so the Agent's heavier dependencies are not installed.

Theme and fonts come from `.streamlit/config.toml` at the repository root. Optional settings
are listed in `.streamlit/secrets.toml.example`; copy it to `.streamlit/secrets.toml` locally
(that file is git-ignored) or paste the values into the app's Secrets on Cloud.

| Setting | Default | Use |
|---|---|---|
| `LOGPULSE_DATA_DIR` | `data/published` | Read published files from another folder |
| `LOGPULSE_FULL_EVENTS` | `false` | Locally, search the full event parquet instead of the published lines |
| `LOGPULSE_ADVISOR_URL` | unset | A conversational Agent service (see `docs/API.md`); adds "Ask the Agent" to Investigation |

## Changing or swapping the Agent

The dashboard depends on the data contract in `integration/contract.py`, not on the Agent.

- **The Agent changes internally:** re-run `python -m integration.publish`. Nothing else changes.
- **The Agent renames or moves what it returns:** edit only `integration/adapters/log_analysis_agent.py`.
- **A different Agent:** add `integration/adapters/<name>.py` with a `run(dataset) -> AgentRun`
  function, register it in `integration/adapters/__init__.py`, then
  `python -m integration.publish --agent <name>`.

`validate()` rejects output that does not meet the contract before anything is written, and
`tests/test_dashboard_integration.py` renders every page from a made-up second Agent to prove
the dashboard needs no change.

See `docs/INTEGRATION.md` for the contract, the architecture and known limitations.
