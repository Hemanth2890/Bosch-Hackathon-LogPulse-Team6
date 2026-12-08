# LogPulse web UI

A React app over the agents' published reports. It has no backend: it reads JSON files from
`data/published/`, written by `python -m integration.reports`.

| Page | What it shows |
|---|---|
| Overview | The dataset, the agent pipeline with each agent's test verdicts, activity with labelled failures, the most confident root causes and the highest-priority actions |
| One page per agent | KPIs, **tested results** (each held-out metric against its baseline, with a verdict), its **playbook's definition of done** (Pass / Fail / Unverified, from `playbooks/<agent>.md`), integrity checks, unit tests, the agent's charts, and every row it produced. Click a row for its evidence log lines, timeline and evidence graph |
| Test results | Every agent's held-out results side by side: scoreboard, one dumbbell chart per metric (baseline → agent), both datasets |

## Run

With Docker, from the repository root:

```powershell
docker compose up --build -d
```

Open http://localhost:8080.

Without Docker (Node 20+):

```powershell
npm --prefix web install
```

```powershell
npm --prefix web run dev
```

Open http://localhost:5173. The dev server reads `data/published/` directly.

## When an agent changes

The UI only knows the report contract in `integration/reports/contract.py`, never an agent's
internals. After a teammate changes an agent:

1. Re-run that agent (it writes `data/processed/<dataset>/`).
2. Republish the reports. This reads the agents' outputs and takes seconds:

   ```powershell
   python -m integration.reports --tests
   ```

3. Refresh the browser. No rebuild.

| The change | What to edit |
|---|---|
| Agent logic or numbers change | Nothing. Republish. |
| Agent renames or moves an output, or reports a new metric | Only its adapter: `integration/reports/agents/<agent>.py` |
| A new agent (orchestrator, advisor, ...) | Add `integration/reports/agents/<id>.py` with `build(ctx)` and set `adapter` in `integration/reports/registry.py`. It gets a tab, a pipeline card and a row on Test results automatically |

An adapter that crashes shows "Adapter error" on that agent's page instead of breaking the site.
`tests/test_agent_reports.py` checks the contract.

## How a result is judged

Each held-out metric is compared with a simple baseline (chance, "this part often fails",
always guessing the commonest fault, a coin flip):

- **Beats baseline** (green): at least 1.25× the baseline, or 10 points higher on a 0–1 scale.
- **Barely beats** (amber): better, but by less than that.
- **Does not beat** (red): no better than the baseline.
- **Reported** (grey): no fair baseline exists, so the number is shown but not judged.
- **Not scorable** (dashed): the data cannot measure it (for example, no failures in the test period).

## Design

"Freight Logistics" design system (`npx designdotmd add freight-logistics`): steel grey, near-black
headings, one safety-orange accent used only for interaction (active tab, primary button, focus,
selected row), Oswald headings, IBM Plex Sans body, IBM Plex Mono for ids, timestamps and labels.
Flat, with no gradients. Tokens are in `src/styles.css`. Fonts are bundled, so the UI works offline.
