# Playbook: Recommendation Agent (Agent 4)

## Purpose
For every anomaly, and every predicted risk that has proven skill, say what to do first, where, how sure we are and how long recovery usually takes, citing real log lines.

## When to use
After Log Analysis (anomalies) and Correlation (`rca.parquet`), and optionally Prediction.

```powershell
python -m backend.agents.recommendation_agent openstack bgl
```

## Inputs
| Input | Source |
|---|---|
| anomalies | `data/processed/<ds>/anomalies.parquet`, else published |
| events | the events file Agent 1 used, else published evidence lines |
| RCA incidents | `data/processed/<ds>/rca.parquet` (never its label column `f_gt_incident_ids`) |
| predictions | `predictions.parquet` + `prediction_report.json`, used only when proven |
| labelled incidents | past recovery times (past-only) and scoring |

## Steps
1. Read the fault lines behind each alert: the anomaly's window and scope, or the 30 minutes before a predicted risk.
2. Match every line against the fault rules in `backend/recommendation/playbook.py` (23 rules: BGL, OpenStack, generic).
3. Take the rule that explains most lines as the diagnosis.
4. Compute confidence = rule precision (learned on the first 60% of time) × share of lines explained, capped at 0.95.
5. Pick the target: the rule's own target, else the RCA location, else the host/VM, node, midplanes or scope.
6. Rank up to 3 actions by priority = urgency × confidence × action weight.
7. Attach the expected recovery: median of at least 3 past incidents of that category, else the playbook estimate.
8. Write `recommendations.parquet` through `schema.write`, `recommendation_report.json` and `recommendation_summary.md`.
9. Score on the held-out last 40%, then run the definition-of-done checks.

## Decisions
- If a signal rule (slow VM, API latency, log storm) competes with a message rule, then the signal rule wins only when the message rule explains less than 50% of the fault lines, or is routine output.
- If an action changes the system (mitigate, fix), then `approval_required` is true: a human decides.
- If the RCA found a location and the rule is generic, then the RCA location is the target, unless it is "spread".
- If fewer than 3 past incidents of the category exist, then use the playbook estimate and say so in `recovery_basis`.
- If predictions did not pass the prediction playbook's skill checks, then they are ignored and the reason is written in `inputs.notes`.
- If predictions are used, then only **High** predicted risk gets actions (`prediction_min_level`). On BGL, windows marked Medium are followed by a failure no more often than chance (5.3% vs 5.3%), while High ones are followed about twice as often (10%).
- If no fault line matches any rule, then use the generic rules with low confidence. Never invent a diagnosis.

Settings: `configs/recommendation.yaml`. Fault rules: `backend/recommendation/playbook.py` (`check()` validates them).

## Definition of done
Checked by `definition_of_done` in `backend/recommendation/playbook.py`. Results go to `recommendation_report.json` → `definition_of_done`.

| Check | Evidence |
|---|---|
| every recommendation cites log lines, and all exist | cited vs missing vs rows without evidence |
| every anomaly got at least one action | anomalies without a recommendation |
| predicted risks get an action when there are log lines to cite (none is guessed) | episodes with no log line in the look-back are listed, not guessed |
| actions that change the system need approval | mitigate/fix rows vs `approval_required` |
| predictions used only when they beat the baselines | the input note |
| diagnosis beats always guessing the commonest fault | held-out top-1 vs majority |
| recovery estimate beats the overall median | median error × vs baseline |
| confidence separates real incidents from false alarms | AUC > 0.5 |
| High-priority actions are more often real than average | share real, High vs all |

## Edge cases
- **No labelled incidents in the held-out period** (OpenStack): accuracy checks are Unverified, and no accuracy is claimed.
- **Benign routine lines** (image cache warnings) never outrank a real fault signal.
- **Recovery under a minute** is shown as "under 1 min", not "~0 s".
- **No RCA file**: no incident link or RCA location. This is noted in the report and the agent still runs.
