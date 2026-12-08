
import pandas as pd

from backend.prediction.prediction_features import (
    build_prediction_features,
)


def test_features_are_created():
    signals = pd.DataFrame({
        "window_end": pd.date_range(
            "2026-01-01 10:00",
            periods=4,
            freq="10min",
            tz="UTC",
        ),
        "dataset": ["BGL"] * 4,
        "component": ["node_1"] * 4,
        "log_count": [100, 110, 130, 150],
        "error_count": [2, 4, 10, 15],
        "warning_count": [5, 6, 8, 10],
        "anomaly_score": [0.1, 0.2, 0.6, 0.9],
        "persistence": [0, 0, 1, 2],
        "rare_template_count": [0, 0, 1, 2],
    })

    result = build_prediction_features(signals)

    assert "error_ratio" in result.columns
    assert "past_error_ratio_mean" in result.columns
    assert "hour_sin" in result.columns
    assert len(result) == 4


def test_historical_feature_does_not_use_future_rows():
    signals = pd.DataFrame({
        "window_end": pd.date_range(
            "2026-01-01 10:00",
            periods=3,
            freq="10min",
            tz="UTC",
        ),
        "dataset": ["BGL"] * 3,
        "component": ["node_1"] * 3,
        "log_count": [100, 100, 100],
        "error_count": [10, 20, 90],
        "warning_count": [0, 0, 0],
        "anomaly_score": [0.1, 0.2, 0.9],
        "persistence": [0, 1, 5],
        "rare_template_count": [0, 0, 3],
    })

    result = build_prediction_features(signals)

    expected = 10 / 100

    assert abs(
        result.loc[1, "past_error_ratio_mean"] - expected
    ) < 1e-9
