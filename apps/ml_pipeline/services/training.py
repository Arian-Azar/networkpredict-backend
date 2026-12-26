"""
Trains one MLExperiment from TrafficRecord rows. Called only by the worker
command, never from a request handler.
"""

from __future__ import annotations

import logging
import platform
import time

import numpy as np
import pandas as pd
import sklearn
from django.db import transaction
from django.utils import timezone

from ..models import MLExperiment, ModelArtifact, ModelEvaluation
from .data_loader import load_traffic_dataframe
from .evaluation import compute_metrics
from .feature_engineering import (
    LAG_INTERVALS,
    ROLLING_MEAN_WINDOWS,
    ROLLING_STD_WINDOWS,
    build_features,
)
from .model_registry import ALGORITHMS, build_estimator, resolve_hyperparameters
from .persistence_baseline import baseline_predictions
from .preprocessing import align_to_interval, preprocess
from .serialization import save_model
from .walk_forward import walk_forward_rows
from .splitting import InsufficientDataError, chronological_split

logger = logging.getLogger(__name__)

HORIZON_INTERVALS = 1
SEEDED_ALGORITHMS = ("random_forest", "gradient_boosting")


class TrainingFailed(Exception):
    pass


def prepare_frame(dataset, network):
    raw, load_stats = load_traffic_dataframe(dataset, network)
    clean, preprocessing_stats = preprocess(raw)
    aligned, off_grid = align_to_interval(clean, dataset.aggregation_interval_seconds)
    return aligned, load_stats, {**preprocessing_stats.as_dict(), "off_grid_rows_dropped": off_grid}


def run_experiment(experiment: MLExperiment) -> MLExperiment:
    start_time = time.monotonic()
    experiment.status = MLExperiment.Status.RUNNING
    experiment.started_at = timezone.now()
    experiment.attempt_count += 1
    experiment.failure_reason = ""
    experiment.save(update_fields=["status", "started_at", "attempt_count", "failure_reason"])

    try:
        _train(experiment, start_time)
    except InsufficientDataError as exc:
        _mark_failed(experiment, str(exc))
        raise TrainingFailed(str(exc)) from exc
    except Exception as exc:
        logger.exception("Training failed for experiment %s", experiment.pk)
        _mark_failed(experiment, f"Training failed ({type(exc).__name__}). See the worker log.")
        raise
    return experiment


def _train(experiment: MLExperiment, start_time: float) -> None:
    interval = experiment.dataset.aggregation_interval_seconds
    frame, load_stats, preprocessing_stats = prepare_frame(experiment.dataset, experiment.network)
    horizons = experiment.horizons or [HORIZON_INTERVALS]
    overrides = experiment.feature_config.get("hyperparameters", {})
    hyperparameters_used = {}
    for algorithm in ALGORITHMS:
        hyperparameters = resolve_hyperparameters(algorithm, overrides.get(algorithm))
        if algorithm in SEEDED_ALGORITHMS:
            hyperparameters["random_state"] = experiment.random_seed
        hyperparameters_used[algorithm] = hyperparameters

    baselines, trained, walk_rows = {}, [], []
    for horizon in horizons:
        feature_set = build_features(
            frame,
            horizon_intervals=horizon,
            packets_available=load_stats.packets_available,
            flows_available=load_stats.flows_available,
        )
        train_df, val_df, test_df, boundaries = chronological_split(feature_set.dataframe)
        if horizon > 1:
            train_df, val_df = train_df.iloc[: 1 - horizon], val_df.iloc[: 1 - horizon]
            boundaries = {
                **boundaries,
                "train_end": train_df.index[-1].isoformat(),
                "validation_end": val_df.index[-1].isoformat(),
                "train_rows": len(train_df),
                "validation_rows": len(val_df),
            }
        if horizon == horizons[0]:
            split_boundaries, first_set = boundaries, feature_set
        splits = {"validation": val_df, "test": test_df}
        columns, target = feature_set.feature_columns, feature_set.target_column
        baselines[str(horizon)] = {
            name: compute_metrics(part[target], baseline_predictions(part)) for name, part in splits.items()
        }
        for algorithm in ALGORITHMS:
            estimator = build_estimator(algorithm, hyperparameters_used[algorithm])
            estimator.fit(train_df[columns], train_df[target])
            evaluations = {
                name: {**compute_metrics(part[target], estimator.predict(part[columns])), "sample_count": len(part)}
                for name, part in splits.items()
            }
            path = save_model(estimator, experiment.id, f"{algorithm}_h{horizon}")
            trained.append((algorithm, horizon, path, evaluations))
        if experiment.walk_forward_folds:
            walk_rows += walk_forward_rows(
                feature_set, horizon, experiment.walk_forward_folds, hyperparameters_used
            )
    feature_set = first_set
    columns, target = feature_set.feature_columns, feature_set.target_column

    metadata = {
        "target": "bytes_total",
        "target_unit": "bytes per interval",
        "aggregation_interval_seconds": interval,
        "random_seed": experiment.random_seed,
        "preprocessing": {
            "negative_values": "row dropped",
            "time_grid": "aligned to the aggregation interval",
            "missing_intervals": "left missing; rows without full history are excluded",
            "scaling": "none",
        },
        "training_start": split_boundaries["train_start"],
        "training_end": split_boundaries["train_end"],
        "python": platform.python_version(),
        "scikit_learn": sklearn.__version__,
        "numpy": np.__version__,
        "pandas": pd.__version__,
    }

    with transaction.atomic():
        experiment.artifacts.all().delete()
        for algorithm, horizon, file_path, evaluations in trained:
            artifact = ModelArtifact.objects.create(
                experiment=experiment,
                algorithm=algorithm,
                horizon_intervals=horizon,
                file_path=file_path,
                feature_schema=columns,
                parameters=hyperparameters_used[algorithm],
                metadata=metadata,
            )
            ModelEvaluation.objects.bulk_create(
                ModelEvaluation(model_artifact=artifact, split=split, **metrics)
                for split, metrics in evaluations.items()
            )

        experiment.feature_config = {
            "lag_intervals": list(LAG_INTERVALS),
            "rolling_mean_windows": list(ROLLING_MEAN_WINDOWS),
            "rolling_std_windows": list(ROLLING_STD_WINDOWS),
            "temporal_features": ["hour_sin", "hour_cos", "dow_sin", "dow_cos", "is_weekend"],
            "target": target,
            "horizon_intervals": HORIZON_INTERVALS,
            "hyperparameters": hyperparameters_used,
            "optional_features_omitted": feature_set.optional_features_omitted,
            "preprocessing_stats": preprocessing_stats,
            "rows_dropped_missing_history": feature_set.rows_dropped_missing_history,
            "load_issues": load_stats.issues,
            "training_duration_seconds": time.monotonic() - start_time,
        }
        experiment.split_boundaries = split_boundaries
        experiment.baseline_metrics = baselines if len(horizons) > 1 else baselines[str(horizons[0])]
        experiment.walk_forward = (
            {"status": "completed", "folds": experiment.walk_forward_folds, "results": walk_rows}
            if walk_rows
            else {}
        )
        experiment.status = MLExperiment.Status.COMPLETED
        experiment.completed_at = timezone.now()
        experiment.save()


def _mark_failed(experiment: MLExperiment, reason: str) -> None:
    experiment.status = MLExperiment.Status.FAILED
    experiment.failure_reason = reason
    experiment.completed_at = timezone.now()
    experiment.save(update_fields=["status", "failure_reason", "completed_at"])
