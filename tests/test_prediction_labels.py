
import pandas as pd

from backend.prediction.label_builder import (
    build_incident_labels,
)


def test_incident_within_future_horizon_is_positive():
    windows = pd.DataFrame({
        "window_end": pd.date_range(
            "2026-01-01 10:00",
            periods=5,
            freq="10min",
            tz="UTC",
        ),
        "component": ["nova-api"] * 5,
        "dataset": ["OpenStack"] * 5,
    })

    incidents = pd.DataFrame({
        "incident_id": ["INC001"],
        "dataset": ["OpenStack"],
        "start_time": [
            pd.Timestamp("2026-01-01 10:30", tz="UTC")
        ],
        "components": [["nova-api"]],
    })

    result = build_incident_labels(
        windows,
        incidents,
        horizon_minutes=20,
        coverage_end=pd.Timestamp(
            "2026-01-01 11:00", tz="UTC"
        ),
    )

    labels = result.set_index("window_end")[
        "target_incident"
    ]

    assert labels.loc[
        pd.Timestamp("2026-01-01 10:10", tz="UTC")
    ] == 1

    assert labels.loc[
        pd.Timestamp("2026-01-01 10:20", tz="UTC")
    ] == 1


def test_incident_for_another_component_is_not_positive():
    windows = pd.DataFrame({
        "window_end": pd.date_range(
            "2026-01-01 10:00",
            periods=4,
            freq="10min",
            tz="UTC",
        ),
        "component": ["nova-api"] * 4,
        "dataset": ["OpenStack"] * 4,
    })

    incidents = pd.DataFrame({
        "incident_id": ["INC002"],
        "dataset": ["OpenStack"],
        "start_time": [
            pd.Timestamp("2026-01-01 10:20", tz="UTC")
        ],
        "components": [["nova-compute"]],
    })

    result = build_incident_labels(
        windows,
        incidents,
        horizon_minutes=10,
        coverage_end=pd.Timestamp(
            "2026-01-01 10:50", tz="UTC"
        ),
    )

    assert result["target_incident"].sum() == 0


def test_incomplete_future_horizon_is_removed():
    windows = pd.DataFrame({
        "window_end": pd.date_range(
            "2026-01-01 10:00",
            periods=5,
            freq="10min",
            tz="UTC",
        ),
        "component": ["nova-api"] * 5,
    })

    incidents = pd.DataFrame({
        "start_time": [],
        "components": [],
    })

    result = build_incident_labels(
        windows,
        incidents,
        horizon_minutes=20,
        coverage_end=pd.Timestamp(
            "2026-01-01 10:40", tz="UTC"
        ),
    )

    assert result["window_end"].max() == pd.Timestamp(
        "2026-01-01 10:20", tz="UTC"
    )
