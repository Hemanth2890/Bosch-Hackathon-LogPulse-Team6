
import numpy as np
import pandas as pd

from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)

from backend.prediction.label_builder import _parse_components


def evaluate_predictions(
    test: pd.DataFrame,
    probabilities,
    incidents: pd.DataFrame,
    threshold: float,
    horizon_minutes: int = 30,
    cooldown_minutes: int = 30,
):
    result = test.copy()

    result["risk_probability"] = probabilities
    result["predicted_incident"] = (
        result["risk_probability"] >= threshold
    ).astype(int)

    y_true = result["target_incident"].astype(int)
    y_pred = result["predicted_incident"]

    metrics = {
        "precision": float(
            precision_score(
                y_true, y_pred, zero_division=0
            )
        ),
        "recall": float(
            recall_score(
                y_true, y_pred, zero_division=0
            )
        ),
        "f1": float(
            f1_score(
                y_true, y_pred, zero_division=0
            )
        ),
        "pr_auc": (
            float(average_precision_score(
                y_true, result["risk_probability"]
            ))
            if y_true.nunique() == 2
            else None
        ),
        "roc_auc": (
            float(roc_auc_score(
                y_true, result["risk_probability"]
            ))
            if y_true.nunique() == 2
            else None
        ),
        "brier_score": float(
            brier_score_loss(
                y_true, result["risk_probability"]
            )
        ),
    }

    # Group adjacent positive predictions into alert episodes.
    grouping = ["component"]
    if "dataset" in result.columns:
        grouping.insert(0, "dataset")

    alert_episodes = []

    cooldown = pd.Timedelta(
        minutes=cooldown_minutes
    )

    for key, group in result.groupby(
        grouping, dropna=False
    ):
        group = group.sort_values("window_end")

        active_episode = []

        for _, row in group.iterrows():
            if row["predicted_incident"] == 1:
                if active_episode:
                    previous_time = active_episode[-1]["window_end"]

                    if row["window_end"] - previous_time > cooldown:
                        alert_episodes.append(active_episode)
                        active_episode = []

                active_episode.append(row.to_dict())

            elif active_episode:
                alert_episodes.append(active_episode)
                active_episode = []

        if active_episode:
            alert_episodes.append(active_episode)

    false_alerts = 0

    for episode in alert_episodes:
        # An alert episode is considered successful if at least
        # one of its windows has a positive future-incident label.
        episode_has_incident = any(
            int(row["target_incident"]) == 1
            for row in episode
        )

        if not episode_has_incident:
            false_alerts += 1

    duration = (
        result["window_end"].max()
        - result["window_end"].min()
    ).total_seconds() / 86400

    metrics["false_alarms"] = int(false_alerts)
    metrics["false_alarms_per_day"] = float(
        false_alerts / max(duration, 1 / 1440)
    )

    # Calculate lead time for incidents that had at least one
    # matching prediction before their start.
    horizon = pd.Timedelta(minutes=horizon_minutes)
    lead_times = []

    incident_data = incidents.copy()
    incident_data["start_time"] = pd.to_datetime(
        incident_data["start_time"],
        utc=True,
        errors="coerce",
    )

    for _, incident in incident_data.dropna(
        subset=["start_time"]
    ).iterrows():

        components = _parse_components(
            incident["components"]
        )

        for component in components:
            candidates = result[
                (result["component"].astype(str) == component)
                & (result["predicted_incident"] == 1)
                & (result["window_end"] < incident["start_time"])
                & (
                    result["window_end"]
                    >= incident["start_time"] - horizon
                )
            ]

            if (
                "dataset" in result.columns
                and "dataset" in incident_data.columns
            ):
                candidates = candidates[
                    candidates["dataset"].astype(str)
                    == str(incident["dataset"])
                ]

            if not candidates.empty:
                earliest_alert = candidates[
                    "window_end"
                ].min()

                lead_minutes = (
                    incident["start_time"] - earliest_alert
                ).total_seconds() / 60

                lead_times.append(lead_minutes)

    metrics["matched_incidents"] = len(lead_times)

    metrics["mean_lead_time_minutes"] = (
        float(np.mean(lead_times))
        if lead_times else None
    )

    metrics["median_lead_time_minutes"] = (
        float(np.median(lead_times))
        if lead_times else None
    )

    return metrics, result
