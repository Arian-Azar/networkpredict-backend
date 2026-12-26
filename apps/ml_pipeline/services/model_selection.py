"""
Compares the three trained models within one experiment (Section 6/7 of
the Week 2 brief). No hyperparameter search here - that is an explicit
limitation of the proposal (Section 16); this only ranks the three fixed-
configuration models already trained by services/training.py.
"""

from __future__ import annotations

from ..models import MLExperiment, ModelArtifact


def select_best_model(experiment: MLExperiment, split: str = "validation") -> ModelArtifact:
    """Returns the ModelArtifact with the lowest RMSE on the given split."""
    artifacts = experiment.artifacts.filter(horizon_intervals=min(experiment.horizons or [1])).prefetch_related(
        "evaluations"
    )
    scored = []
    for artifact in artifacts:
        evaluation = next((e for e in artifact.evaluations.all() if e.split == split), None)
        if evaluation is not None:
            scored.append((evaluation.rmse, artifact))

    if not scored:
        raise ValueError(f"No '{split}' evaluations found for experiment {experiment.id}.")

    scored.sort(key=lambda pair: pair[0])
    return scored[0][1]


def comparison_table(experiment: MLExperiment) -> list[dict]:
    """A plain list of rows suitable for an API response or a printed table."""
    rows = []
    for artifact in experiment.artifacts.prefetch_related("evaluations"):
        for evaluation in artifact.evaluations.all():
            rows.append(
                {
                    "algorithm": artifact.algorithm,
                    "horizon_intervals": artifact.horizon_intervals,
                    "split": evaluation.split,
                    "mae": evaluation.mae,
                    "mse": evaluation.mse,
                    "rmse": evaluation.rmse,
                    "r2": evaluation.r2,
                }
            )
    baselines = experiment.baseline_metrics
    if not any(key.isdigit() for key in baselines):
        baselines = {str(min(experiment.horizons or [1])): baselines}
    for horizon, splits in baselines.items():
        for split, metrics in splits.items():
            rows.append(
                {"algorithm": "persistence_baseline", "horizon_intervals": int(horizon), "split": split, **metrics}
            )
    return rows
