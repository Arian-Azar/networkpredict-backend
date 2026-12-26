from __future__ import annotations

from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import LinearRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

DEFAULT_HYPERPARAMETERS = {
    "linear_regression": {},
    "random_forest": {"n_estimators": 200, "max_depth": None, "random_state": 42},
    "gradient_boosting": {"n_estimators": 200, "learning_rate": 0.1, "max_depth": 3, "random_state": 42},
}

ALGORITHMS = ("linear_regression", "random_forest", "gradient_boosting")


def build_estimator(algorithm: str, hyperparameters: dict | None = None):
    hyperparameters = hyperparameters or {}

    if algorithm == "linear_regression":
        return Pipeline([
            ("scaler", StandardScaler()),
            ("model", LinearRegression(**hyperparameters)),
        ])

    if algorithm == "random_forest":
        return RandomForestRegressor(**hyperparameters)

    if algorithm == "gradient_boosting":
        return GradientBoostingRegressor(**hyperparameters)

    raise ValueError(f"Unknown algorithm: {algorithm}")


def resolve_hyperparameters(algorithm: str, overrides: dict | None) -> dict:
    merged = dict(DEFAULT_HYPERPARAMETERS[algorithm])
    if overrides:
        merged.update(overrides)
    return merged
