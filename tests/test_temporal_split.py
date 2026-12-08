
import pandas as pd

from backend.prediction.temporal_split import temporal_split


def test_temporal_split_is_chronological():
    data = pd.DataFrame({
        "window_end": pd.date_range(
            "2026-01-01",
            periods=200,
            freq="5min",
            tz="UTC",
        ),
        "target_incident": [0, 1] * 100,
    })

    result = temporal_split(
        data,
        horizon_minutes=30,
    )

    train = result["train"]
    validation = result["validation"]
    test = result["test"]

    assert train["window_end"].max() < validation[
        "window_end"
    ].min()

    assert validation["window_end"].max() < test[
        "window_end"
    ].min()

    embargo = pd.Timedelta(minutes=30)

    assert (
        validation["window_end"].min()
        - train["window_end"].max()
    ) >= embargo

    assert (
        test["window_end"].min()
        - validation["window_end"].max()
    ) >= embargo
