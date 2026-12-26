import numpy as np
from sklearn.model_selection import TimeSeriesSplit

from .evaluation import compute_metrics
from .model_registry import ALGORITHMS, build_estimator
from .persistence_baseline import baseline_predictions


def _summary(values):
    present = [value for value in values if value is not None]
    if not present:
        return {"mean": None, "std": None}
    return {"mean": float(np.mean(present)), "std": float(np.std(present))}


def walk_forward_rows(feature_set, horizon, folds, hyperparameters):
    frame = feature_set.dataframe
    columns, target = feature_set.feature_columns, feature_set.target_column
    if folds < 2 or len(frame) // (folds + 1) < 10:
        return []
    scores = {algorithm: [] for algorithm in ALGORITHMS}
    baseline = []
    for train_index, test_index in TimeSeriesSplit(n_splits=folds, gap=horizon - 1).split(frame):
        train, test = frame.iloc[train_index], frame.iloc[test_index]
        baseline.append(compute_metrics(test[target], baseline_predictions(test))["rmse"])
        for algorithm in ALGORITHMS:
            estimator = build_estimator(algorithm, hyperparameters[algorithm])
            estimator.fit(train[columns], train[target])
            scores[algorithm].append(compute_metrics(test[target], estimator.predict(test[columns])))
    reference = float(np.mean(baseline))
    return [
        {
            "algorithm": algorithm,
            "horizon_intervals": horizon,
            "mae": _summary([score["mae"] for score in results]),
            "rmse": _summary([score["rmse"] for score in results]),
            "r2": _summary([score["r2"] for score in results]),
            "rmse_per_fold": [score["rmse"] for score in results],
            "rmse_skill_vs_persistence": (
                1 - float(np.mean([score["rmse"] for score in results])) / reference if reference else None
            ),
        }
        for algorithm, results in scores.items()
    ]
