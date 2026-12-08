# Incident Prediction Agent (Day 2, Agent 3)

```powershell
python -m backend.agents.prediction_agent openstack bgl
python -m pytest -q tests/test_prediction_schema_adapter.py tests/test_prediction_agent.py
```

For every component (whole system, each service, each rack) and 5-minute window, it estimates the risk of a labelled incident in the next 30 minutes and how soon one is likely, using only data up to that window.

| Part | File |
|---|---|
| Model, features, labels, split, evaluation (prediction owner's code, unchanged) | `backend/prediction/{risk_model,prediction_features,label_builder,temporal_split,prediction_evaluator}.py` |
| Team schema in and out, risk levels, time to failure | `backend/prediction/schema_adapter.py` |
| Definition-of-done checks | `backend/prediction/playbook.py` |
| Agent + LangGraph node (`analyze(dataset)`, `run(state)`) | `backend/agents/prediction_agent.py` |
| Settings | `configs/prediction.yaml` |
| Rules, decisions, edge cases | [playbooks/prediction.md](playbooks/prediction.md) |

Outputs go to `data/processed/<ds>/`:
- `predictions.parquet` (schema `predictions`, written only after the training period)
- `prediction_report.json` (metrics, baselines, time to failure, `definition_of_done`)
- `prediction_model.joblib`

The dashboard's **Risk forecast** page shows the Medium and High rows.

## Results (BGL, scored on the last 20% of time only)

| Check | Result |
|---|---|
| PR-AUC | 0.037, against 0.011 by chance and 0.035 for "this component often fails" |
| Incidents warned about | 31%, median 27 min ahead; 4.8 false alarms a day |
| Time to failure | off by 7.5 min, the same as always guessing 15 min |
| Definition of done | 5 pass, **2 fail**: not 1.25× better than the component base rate; time to failure no better than guessing |

The model mostly learns which parts fail often, not when they will fail. The Recommendation agent therefore ignores its predictions (`use_predictions: proven`).

OpenStack: all 4 labelled failures fall in the training period, so nothing can be scored. The checks are Unverified.
