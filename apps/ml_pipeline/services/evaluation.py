"""MAE/MSE/RMSE/R2 computed the same way for every model and the baseline (Section 7)."""

from __future__ import annotations

import math

from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score


def compute_metrics(y_true, y_pred) -> dict:
    mae = mean_absolute_error(y_true, y_pred)
    mse = mean_squared_error(y_true, y_pred)
    constant = len(y_true) < 2 or len(set(map(float, y_true))) == 1
    return {
        "mae": float(mae),
        "mse": float(mse),
        "rmse": float(math.sqrt(mse)),
        "r2": None if constant else float(r2_score(y_true, y_pred)),
    }
