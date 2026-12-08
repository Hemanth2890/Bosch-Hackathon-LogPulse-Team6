# Agent playbooks

One playbook per agent, in the same format: Purpose, When to use, Inputs (with source), Steps, Decisions (if X then Y), Definition of done, Edge cases.

The definition of done is not just text. Each agent runs its checks after every run and writes them to its report under `definition_of_done`, each with a status (Pass / Fail / Unverified = data missing to decide) and the observable evidence. A Fail is reported, never hidden.

| Agent | Playbook | Checks in code | Report |
|---|---|---|---|
| 0 Orchestrator | [orchestrator.md](orchestrator.md) | `backend/orchestration/orchestrator.py` (`definition_of_done`) | `orchestrator_run.json` |
| 1 Log analysis | [log_analysis.md](log_analysis.md) | `backend/detection/playbook.py` | `summary.json` |
| 2 Correlation / root cause | [correlation.md](correlation.md) | `backend/correlation/playbook.py` | `rca_report.json` |
| 3 Incident prediction | [prediction.md](prediction.md) | `backend/prediction/playbook.py` | `prediction_report.json` |
| 4 Recommendation | [recommendation.md](recommendation.md) | `backend/recommendation/playbook.py` (fault rules + checks) | `recommendation_report.json` |

When a check is wrong, change the rule in the playbook and in the agent's settings or code, then rerun the agent.
