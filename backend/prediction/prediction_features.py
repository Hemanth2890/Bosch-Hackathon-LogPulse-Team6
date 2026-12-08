
import numpy as np
import pandas as pd


NUMERIC_FEATURES = [
    "log_count",
    "error_count",
    "warning_count",
    "error_ratio",
    "anomaly_score",
    "persistence",
    "rare_template_count",
    "log_count_change",
    "error_ratio_change",
    "past_error_ratio_mean",
    "past_anomaly_mean",
    "hour_sin",
    "hour_cos",
]


CATEGORICAL_FEATURES = [
    "component",
    "dataset",
]


def build_prediction_features(
    signals: pd.DataFrame,
) -> pd.DataFrame:

    required = {"window_end", "component"}

    if not required.issubset(signals.columns):
        raise ValueError(
            f"Signals must contain {required}"
        )

    df = signals.copy()

    df["window_end"] = pd.to_datetime(
        df["window_end"], utc=True, errors="coerce"
    )

    df = df.dropna(
        subset=["window_end", "component"]
    ).copy()

    if "dataset" not in df.columns:
        df["dataset"] = "unknown"

    base_numeric = [
        "log_count",
        "error_count",
        "warning_count",
        "error_ratio",
        "anomaly_score",
        "persistence",
        "rare_template_count",
    ]

    for column in base_numeric:
        if column not in df.columns:
            df[column] = np.nan

        df[column] = pd.to_numeric(
            df[column], errors="coerce"
        )

    # Derive error ratio if it was not supplied.
    derived_ratio = (
        df["error_count"]
        / df["log_count"].replace(0, np.nan)
    )

    df["error_ratio"] = (
        df["error_ratio"].fillna(derived_ratio)
    )

    df = df.sort_values(
        ["dataset", "component", "window_end"]
    ).reset_index(drop=True)

    group_columns = ["dataset", "component"]
    grouped = df.groupby(
        group_columns, sort=False
    )

    # Current change compared with the previous observed window.
    df["log_count_change"] = grouped[
        "log_count"
    ].diff()

    df["error_ratio_change"] = grouped[
        "error_ratio"
    ].diff()

    # Past-only rolling averages. shift(1) prevents the current
    # row from being included in these historical averages.
    df["past_error_ratio_mean"] = grouped[
        "error_ratio"
    ].transform(
        lambda s: s.shift(1).rolling(
            window=3, min_periods=1
        ).mean()
    )

    df["past_anomaly_mean"] = grouped[
        "anomaly_score"
    ].transform(
        lambda s: s.shift(1).rolling(
            window=3, min_periods=1
        ).mean()
    )

    # Cyclical time-of-day features.
    hour = (
        df["window_end"].dt.hour
        + df["window_end"].dt.minute / 60.0
    )

    df["hour_sin"] = np.sin(
        2 * np.pi * hour / 24
    )

    df["hour_cos"] = np.cos(
        2 * np.pi * hour / 24
    )

    return df
