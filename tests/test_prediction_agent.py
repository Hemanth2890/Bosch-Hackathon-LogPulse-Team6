
import pandas as pd

from backend.prediction.incident_prediction_agent import (
    IncidentPredictionAgent,
)


def test_prediction_agent_end_to_end(tmp_path):
    times = pd.date_range(
        "2026-01-01",
        periods=600,
        freq="15min",
        tz="UTC",
    )

    signals = pd.DataFrame({
        "window_end": times,
        "dataset": ["BGL"] * len(times),
        "component": ["node_001"] * len(times),
        "log_count": [100] * len(times),
        "error_count": [2] * len(times),
        "warning_count": [5] * len(times),
        "error_ratio": [0.02] * len(times),
        "anomaly_score": [0.1] * len(times),
        "persistence": [0] * len(times),
        "rare_template_count": [0] * len(times),
    })

    # Create synthetic signal increases before incidents.
    for index in [98, 99, 198, 199, 298, 299,
                  398, 399, 498, 499]:
        signals.loc[index, "error_count"] = 30
        signals.loc[index, "error_ratio"] = 0.30
        signals.loc[index, "anomaly_score"] = 0.90
        signals.loc[index, "persistence"] = 3

    incidents = pd.DataFrame({
        "incident_id": [
            "INC001", "INC002", "INC003",
            "INC004", "INC005",
        ],
        "dataset": ["BGL"] * 5,
        "start_time": [
            times[index]
            for index in [100, 200, 300, 400, 500]
        ],
        "components": [
            ["node_001"] for _ in range(5)
        ],
    })

    model_path = tmp_path / "incident_model.joblib"

    agent = IncidentPredictionAgent(
        horizon_minutes=30,
        model_path=str(model_path),
    )

    result = agent.train_and_evaluate(
        signals=signals,
        incidents=incidents,
        coverage_end=times[-1],
    )

    assert result["status"] == "SUCCESS"
    assert result["training_rows"] > 0
    assert result["validation_rows"] > 0
    assert result["test_rows"] > 0
    assert "pr_auc" in result["metrics"]
    assert model_path.exists()
