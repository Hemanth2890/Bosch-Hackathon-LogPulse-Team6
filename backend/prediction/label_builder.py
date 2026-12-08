import ast

import pandas as pd


def _parse_components(value):
    """Convert a component field into a list of component names."""
    if isinstance(value, (list, tuple, set)):
        return [str(x).strip() for x in value if str(x).strip()]

    if value is None:
        return []

    if isinstance(value, float) and pd.isna(value):
        return []

    if isinstance(value, str):
        value = value.strip()

        if not value:
            return []

        # Support Python-list-like strings.
        if value.startswith("[") and value.endswith("]"):
            try:
                parsed = ast.literal_eval(value)
                if isinstance(parsed, (list, tuple, set)):
                    return [
                        str(x).strip()
                        for x in parsed
                        if str(x).strip()
                    ]
            except (ValueError, SyntaxError):
                pass

        # Support comma-separated component names.
        return [
            x.strip()
            for x in value.split(",")
            if x.strip()
        ]

    return [str(value).strip()]


def build_incident_labels(
    windows: pd.DataFrame,
    incidents: pd.DataFrame,
    horizon_minutes: int = 30,
    coverage_end=None,
) -> pd.DataFrame:
    """
    Label each component observation window.

    Positive:
        A new incident starts strictly after the observation time
        and within the configured prediction horizon.

    Negative:
        No incident starts in that horizon, provided the dataset
        is known to cover the entire horizon.

    Rows without sufficient future coverage are removed.
    """

    required_windows = {"window_end", "component"}
    required_incidents = {
        "start_time",
        "components",
    }

    if not required_windows.issubset(windows.columns):
        raise ValueError(
            f"Windows must contain {required_windows}"
        )

    if not required_incidents.issubset(incidents.columns):
        raise ValueError(
            f"Incidents must contain {required_incidents}"
        )

    if horizon_minutes <= 0:
        raise ValueError("horizon_minutes must be positive")

    result = windows.copy()
    incident_data = incidents.copy()

    result["window_end"] = pd.to_datetime(
        result["window_end"], utc=True, errors="coerce"
    )

    incident_data["start_time"] = pd.to_datetime(
        incident_data["start_time"],
        utc=True,
        errors="coerce",
    )

    if "end_time" in incident_data.columns:
        incident_data["end_time"] = pd.to_datetime(
            incident_data["end_time"],
            utc=True,
            errors="coerce",
        )
    else:
        incident_data["end_time"] = pd.NaT

    result = result.dropna(
        subset=["window_end", "component"]
    ).copy()

    incident_data = incident_data.dropna(
        subset=["start_time"]
    ).copy()

    if coverage_end is None:
        if result.empty:
            raise ValueError("No valid observation windows")

        coverage_end = result["window_end"].max()
    else:
        coverage_end = pd.to_datetime(
            coverage_end, utc=True
        )

    horizon = pd.Timedelta(minutes=horizon_minutes)

    # Only retain observations for which the full future horizon
    # is covered by the available dataset.
    result = result[
        result["window_end"] + horizon <= coverage_end
    ].copy()

    result["target_incident"] = 0

    if result.empty:
        return result

    use_dataset = (
        "dataset" in result.columns
        and "dataset" in incident_data.columns
    )

    incident_rows = []

    for _, incident in incident_data.iterrows():
        components = _parse_components(
            incident["components"]
        )

        for component in components:
            row = {
                "component": component,
                "incident_start": incident["start_time"],
            }

            if use_dataset:
                row["dataset"] = incident["dataset"]

            incident_rows.append(row)

    expanded = pd.DataFrame(incident_rows)

    if expanded.empty:
        return result

    # Index incident start times by component and, when available,
    # dataset to avoid cross-dataset component-name collisions.
    group_columns = (
        ["dataset", "component"]
        if use_dataset
        else ["component"]
    )

    result["_row_id"] = range(len(result))

    for key, group in result.groupby(
        group_columns, dropna=False
    ):
        if not isinstance(key, tuple):
            key = (key,)

        mask = pd.Series(True, index=expanded.index)

        for column, value in zip(group_columns, key):
            mask &= expanded[column].astype(str).eq(str(value))

        matching_incidents = expanded.loc[
            mask, "incident_start"
        ].sort_values()

        if matching_incidents.empty:
            continue

        incident_times = matching_incidents.to_numpy(
            dtype="datetime64[ns]"
        )

        observation_times = group["window_end"].to_numpy(
            dtype="datetime64[ns]"
        )

        # side="right" ensures that an incident starting exactly
        # at the observation cutoff is not treated as future.
        positions = incident_times.searchsorted(
            observation_times, side="right"
        )

        for row_id, position, observation_time in zip(
            group["_row_id"],
            positions,
            observation_times,
        ):
            if position >= len(incident_times):
                continue

            next_incident = incident_times[position]

            if (
                next_incident
                <= observation_time + horizon.to_timedelta64()
            ):
                result.loc[
                    result["_row_id"] == row_id,
                    "target_incident",
                ] = 1

    result = result.drop(columns=["_row_id"])

    return result.reset_index(drop=True)
