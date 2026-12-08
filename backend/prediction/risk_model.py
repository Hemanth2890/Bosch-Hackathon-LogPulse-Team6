
import joblib
import pandas as pd

from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import precision_recall_curve
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from backend.prediction.prediction_features import (
    NUMERIC_FEATURES,
    CATEGORICAL_FEATURES,
)


class RiskModel:

    def __init__(self):
        self.pipeline = None
        self.threshold = 0.5

    def _create_pipeline(self):
        numeric_pipeline = Pipeline([
            (
                "imputer",
                SimpleImputer(strategy="median"),
            ),
            (
                "scaler",
                StandardScaler(),
            ),
        ])

        categorical_pipeline = Pipeline([
            (
                "imputer",
                SimpleImputer(strategy="most_frequent"),
            ),
            (
                "encoder",
                OneHotEncoder(handle_unknown="ignore"),
            ),
        ])

        preprocessing = ColumnTransformer([
            (
                "numeric",
                numeric_pipeline,
                NUMERIC_FEATURES,
            ),
            (
                "categorical",
                categorical_pipeline,
                CATEGORICAL_FEATURES,
            ),
        ])

        return Pipeline([
            ("preprocessing", preprocessing),
            (
                "classifier",
                LogisticRegression(
                    max_iter=1000,
                    class_weight="balanced",
                    random_state=42,
                ),
            ),
        ])

    def fit(
        self,
        train: pd.DataFrame,
        validation: pd.DataFrame,
        target_column: str = "target_incident",
    ):
        required = set(
            NUMERIC_FEATURES
            + CATEGORICAL_FEATURES
            + [target_column]
        )

        if not required.issubset(train.columns):
            raise ValueError(
                f"Training data missing: {required - set(train.columns)}"
            )

        if not required.issubset(validation.columns):
            raise ValueError(
                "Validation data does not contain the required features"
            )

        X_train = train[
            NUMERIC_FEATURES + CATEGORICAL_FEATURES
        ]

        y_train = train[target_column].astype(int)

        if y_train.nunique() < 2:
            raise ValueError(
                "Training data must contain both positive and negative labels"
            )

        self.pipeline = self._create_pipeline()

        # Imputation, scaling, encoding and model fitting are
        # all learned from the training data only.
        self.pipeline.fit(X_train, y_train)

        # Choose a threshold using validation data only.
        X_validation = validation[
            NUMERIC_FEATURES + CATEGORICAL_FEATURES
        ]

        y_validation = validation[
            target_column
        ].astype(int)

        if y_validation.nunique() >= 2:
            probabilities = self.pipeline.predict_proba(
                X_validation
            )[:, 1]

            precision, recall, thresholds = (
                precision_recall_curve(
                    y_validation,
                    probabilities,
                )
            )

            if len(thresholds) > 0:
                f1_scores = (
                    2 * precision[:-1] * recall[:-1]
                    / (
                        precision[:-1]
                        + recall[:-1]
                        + 1e-12
                    )
                )

                self.threshold = float(
                    thresholds[f1_scores.argmax()]
                )

        return self

    def predict(self, data: pd.DataFrame):
        if self.pipeline is None:
            raise RuntimeError(
                "Model has not been trained"
            )

        X = data[
            NUMERIC_FEATURES + CATEGORICAL_FEATURES
        ]

        probabilities = self.pipeline.predict_proba(X)[:, 1]

        return probabilities

    def save(self, path: str):
        if self.pipeline is None:
            raise RuntimeError(
                "Cannot save an untrained model"
            )

        joblib.dump({
            "pipeline": self.pipeline,
            "threshold": self.threshold,
            "numeric_features": NUMERIC_FEATURES,
            "categorical_features": CATEGORICAL_FEATURES,
        }, path)

    @classmethod
    def load(cls, path: str):
        saved = joblib.load(path)

        model = cls()
        model.pipeline = saved["pipeline"]
        model.threshold = saved["threshold"]

        return model
