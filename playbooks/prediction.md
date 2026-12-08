# Playbook: Incident Prediction Agent (Agent 3)

## Purpose
For every component (whole system, service, rack) and time window, estimate the risk of an incident within the next 30 minutes and how soon it is likely, using only data up to that moment. Then say honestly whether that beats simple baselines.

## When to use
After the Log Analysis Agent has written `windows.parquet` and `anomalies.parquet`, and the labelled `incidents.parquet` exists. Run it before Recommendation, which uses the predictions only if this playbook's skill checks pass.

```powershell
python -m backend.agents.prediction_agent openstack bgl
```

## Inputs
| Input | Source |
|---|---|
| windows | `data/processed/<ds>/windows.parquet`: counts, error rate, new templates per scope and window |
| anomalies | `data/processed/<ds>/anomalies.parquet`: anomaly presence, persistence, evidence `event_id`s |
| labelled incidents | `data/processed/<ds>/incidents.parquet`: training targets, and scoring on the test part only |

## Steps
1. Translate the schema tables into the agent's signals (`schema_adapter.to_signals`); each component is `scope:value`.
2. Build features with the prediction code (`build_prediction_features`). Then add past-only context (`add_history_features`):
   - hours since this component's last incident, and its incidents in the last 24 h and 7 days (starts strictly before the window);
   - errors, anomalies and new templates over the last hour, and errors over the last day (the current window excluded).
3. Label each row: 1 if an incident on that component starts within the horizon.
4. Split by time: train 60%, validation 20%, test 20%, with an embargo of one horizon between the parts.
5. Fit the logistic-regression risk model (balanced class weights) on train.
6. On validation, choose the alert threshold (best F1), the Medium band, and the time-to-failure estimates.
7. Score the test part only, against four baselines: chance, the component's past incident rate, the current error ratio, and "an anomaly is happening now".
8. Write `predictions.parquet` through `schema.write`, only for times after training plus the embargo, together with `prediction_report.json` and the model.
9. Run the definition-of-done checks into the report.

## Decisions
- If a window's score is at or above the validation threshold, then risk is **High** (an alert).
- If it is below that threshold but in the top 10% of validation scores (`medium_top`), then risk is **Medium**. The scores are not calibrated, so a fixed band would mark about 40% of windows Medium.
- Otherwise risk is **Low**.
- If risk is Medium or High, then `time_to_failure_s` is the median time from alert to incident among validation rows of that level that did lead to an incident. If risk is Low, it is left empty.
- If that estimate is not at least `ttf_min_gain` (10%) more accurate than guessing half the horizon on the test part, then it is **withheld**: `time_to_failure_s` is left empty for every row, and the report says why.
- If a row's time is inside the training period plus the embargo, then no prediction is written for it: the model saw it.
- If there is no `incidents.parquet`, then stop with status SKIPPED. If a split part has only one class, stop with NOT_TRAINED; nothing is guessed.
- If an anomaly covers the window, then cite its evidence `event_id`s (up to 5).
- If the test PR-AUC is not at least `min_lift` (1.25×) the best baseline, then the predictions are **not proven**. Recommendation ignores them.

Settings: `configs/prediction.yaml`.

## Definition of done
Checked by `backend/prediction/playbook.py`. Results go to `prediction_report.json` → `definition_of_done`.

| Check | Evidence |
|---|---|
| split is time-ordered with an embargo ≥ the horizon | split boundaries |
| no prediction is written for a time the model trained on | first `as_of` vs end of training + horizon |
| test period has incidents to score against | test positive rate |
| beats chance | test PR-AUC vs positive rate |
| beats "this component often fails" by ≥ 1.25× | test PR-AUC vs component base rate |
| false alarms per day ≤ 10 | false alarms per day on test |
| time-to-failure beats guessing half the horizon by ≥ 10%, or is withheld | median error vs 15 min guess, on warned rows that led to an incident |

## Edge cases
- **OpenStack**: its 4 failures all fall early, so the test part has none. The skill checks are Unverified, and Recommendation does not use these predictions.
- **BGL**: with the agent's own window features alone, it beat chance (PR-AUC 0.037 vs 0.011) but not the component base rate by 1.25× (0.035). It mostly learned which parts fail often. With the past-only history features, test PR-AUC is 0.048 = 1.37× the base rate. The features were chosen on the validation part (0.078 vs 0.046 base rate there).
- **BGL time-to-failure**: incidents arrive about evenly within the 30 minutes. No estimate beats guessing 15 minutes (451 s vs 451 s error), so it is withheld.
- **Label builder speed**: the original builder is very slow on 1M rows. It is called once per component, which gives the same labels.
- **Scores look high** (0.8 and up): balanced class weights inflate them. Read risk levels, not raw scores.
