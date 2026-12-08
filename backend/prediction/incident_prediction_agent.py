
from pathlib import Path

import pandas as pd

from backend.prediction.label_builder import (
    build_incident_labels,
)
from backend.prediction.prediction_features import (
    build_prediction_features,
)
from backend.prediction.temporal_split import (
    temporal_split,
)
from backend.prediction.risk_model import RiskModel
from backend.prediction.prediction_evaluator import (
    evaluate_predictions,
)


class IncidentPredictionAgent:

    def __init__(
        self,
        horizon_minutes: int = 30,
        model_path: str = "models/prediction/incident_model.joblib",
    ):
        self.horizon_minutes = horizon_minutes
        self.model_path = Path(model_path)
        self.model = RiskModel()
        self.is_trained = False

    def train_and_evaluate(
        self,
        signals: pd.DataFrame,
        incidents: pd.DataFrame,
        coverage_end=None,
    ):
        # Step 1: Build prediction features.
        features = build_prediction_features(
            signals
        )

        # Step 2: Build future incident labels.
        labelled = build_incident_labels(
            windows=features,
            incidents=incidents,
            horizon_minutes=self.horizon_minutes,
            coverage_end=coverage_end,
        )

        if labelled.empty:
            raise ValueError(
                "No labelled windows available. "
                "Check incident data and coverage_end."
            )

        if labelled["target_incident"].nunique() < 2:
            raise ValueError(
                "The dataset must contain both positive and "
                "negative prediction examples."
            )

        # Step 3: Chronological split with embargo.
        splits = temporal_split(
            labelled,
            timestamp_column="window_end",
            horizon_minutes=self.horizon_minutes,
        )

        # Step 4: Train and choose the alert threshold
        # using validation data.
        self.model.fit(
            splits["train"],
            splits["validation"],
        )

        # Step 5: Evaluate only on held-out test data.
        test = splits["test"]

        probabilities = self.model.predict(test)

        metrics, test_predictions = evaluate_predictions(
            test=test,
            probabilities=probabilities,
            incidents=incidents,
            threshold=self.model.threshold,
            horizon_minutes=self.horizon_minutes,
        )

        # Step 6: Save model and configuration.
        self.model_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        self.model.save(str(self.model_path))
        self.is_trained = True

        return {
            "agent": "IncidentPredictionAgent",
            "status": "SUCCESS",
            "horizon_minutes": self.horizon_minutes,
            "training_rows": len(splits["train"]),
            "validation_rows": len(splits["validation"]),
            "test_rows": len(splits["test"]),
            "selected_threshold": self.model.threshold,
            "metrics": metrics,
            "test_predictions": test_predictions,
            "split_boundaries": splits["boundaries"],
            "model_path": str(self.model_path),
        }

    def load_model(self):
        self.model = RiskModel.load(
            str(self.model_path)
        )
        self.is_trained = True

    def predict(self, signals: pd.DataFrame):
        if not self.is_trained:
            raise RuntimeError(
                "Train or load the prediction model first"
            )

        features = build_prediction_features(
            signals
        )

        probabilities = self.model.predict(
            features
        )

        result = features[
            ["window_end", "dataset", "component"]
        ].copy()

        result["risk_score"] = probabilities

        result["prediction_horizon_minutes"] = (
            self.horizon_minutes
        )

        result["alert"] = (
            result["risk_score"] >= self.model.threshold
        )

        # These are provisional display bands, not calibrated
        # operational risk categories.
        result["risk_level"] = pd.cut(
            result["risk_score"],
            bins=[-0.001, 0.30, 0.60, 0.80, 1.001],
            labels=[
                "LOW",
                "MODERATE",
                "HIGH",
                "CRITICAL",
            ],
        )

        return result
