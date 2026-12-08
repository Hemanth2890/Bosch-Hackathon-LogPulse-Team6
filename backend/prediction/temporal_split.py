
import pandas as pd


def temporal_split(
    data: pd.DataFrame,
    timestamp_column: str = "window_end",
    horizon_minutes: int = 30,
    train_fraction: float = 0.60,
    validation_fraction: float = 0.20,
):
    if timestamp_column not in data.columns:
        raise ValueError(
            f"Missing timestamp column: {timestamp_column}"
        )

    if horizon_minutes <= 0:
        raise ValueError("Horizon must be positive")

    if not 0 < train_fraction < 1:
        raise ValueError("Invalid train fraction")

    if not 0 < validation_fraction < 1:
        raise ValueError("Invalid validation fraction")

    if train_fraction + validation_fraction >= 1:
        raise ValueError(
            "Train + validation fractions must be below 1"
        )

    df = data.copy()

    df[timestamp_column] = pd.to_datetime(
        df[timestamp_column], utc=True, errors="coerce"
    )

    df = df.dropna(
        subset=[timestamp_column]
    ).sort_values(timestamp_column)

    unique_times = pd.Index(
        df[timestamp_column].drop_duplicates().sort_values()
    )

    if len(unique_times) < 10:
        raise ValueError(
            "Not enough unique timestamps for temporal splitting"
        )

    first_boundary = unique_times[
        int(len(unique_times) * train_fraction)
    ]

    second_boundary = unique_times[
        int(
            len(unique_times)
            * (train_fraction + validation_fraction)
        )
    ]

    embargo = pd.Timedelta(minutes=horizon_minutes)

    train = df[
        df[timestamp_column] <= first_boundary - embargo
    ].copy()

    validation = df[
        (df[timestamp_column] >= first_boundary + embargo)
        & (df[timestamp_column] <= second_boundary - embargo)
    ].copy()

    test = df[
        df[timestamp_column] >= second_boundary + embargo
    ].copy()

    if train.empty or validation.empty or test.empty:
        raise ValueError(
            "Temporal split produced an empty partition. "
            "Use more data or adjust the split fractions."
        )

    return {
        "train": train,
        "validation": validation,
        "test": test,
        "boundaries": {
            "train_validation": first_boundary,
            "validation_test": second_boundary,
            "embargo_minutes": horizon_minutes,
        },
    }
