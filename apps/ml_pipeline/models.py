from django.conf import settings
from django.db import models

from apps.datasets.models import Dataset
from apps.networks.models import Network


class MLExperiment(models.Model):
  
    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        RUNNING = "running", "Running"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    dataset = models.ForeignKey(Dataset, on_delete=models.PROTECT, related_name="experiments")
    network = models.ForeignKey(Network, on_delete=models.PROTECT, related_name="experiments")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.QUEUED)
    feature_config = models.JSONField(default=dict, blank=True)
    split_boundaries = models.JSONField(default=dict, blank=True)
    baseline_metrics = models.JSONField(default=dict, blank=True)
    failure_reason = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="experiments_created"
    )
    horizons = models.JSONField(default=list, blank=True)
    walk_forward_folds = models.PositiveSmallIntegerField(default=0)
    walk_forward = models.JSONField(default=dict, blank=True)
    random_seed = models.PositiveIntegerField(default=42)
    attempt_count = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Experiment {self.id} ({self.dataset.source_type}/{self.network.name}, {self.status})"


class ModelArtifact(models.Model):
    """One trained algorithm within an experiment. Many per experiment (Section 8)."""

    class Algorithm(models.TextChoices):
        LINEAR_REGRESSION = "linear_regression", "Linear Regression"
        RANDOM_FOREST = "random_forest", "Random Forest Regressor"
        GRADIENT_BOOSTING = "gradient_boosting", "Gradient Boosting Regressor"

    experiment = models.ForeignKey(MLExperiment, on_delete=models.CASCADE, related_name="artifacts")
    algorithm = models.CharField(max_length=30, choices=Algorithm.choices)
    horizon_intervals = models.PositiveSmallIntegerField(default=1)
    file_path = models.CharField(max_length=500)
    feature_schema = models.JSONField(default=list, blank=True)
    parameters = models.JSONField(default=dict, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["experiment", "algorithm", "horizon_intervals"], name="unique_experiment_algorithm_horizon")
        ]

    def __str__(self) -> str:
        return f"{self.algorithm} artifact for experiment {self.experiment_id}"


class ModelEvaluation(models.Model):
    """Metrics for one ModelArtifact on one split."""

    class Split(models.TextChoices):
        VALIDATION = "validation", "Validation"
        TEST = "test", "Test"

    model_artifact = models.ForeignKey(ModelArtifact, on_delete=models.CASCADE, related_name="evaluations")
    split = models.CharField(max_length=20, choices=Split.choices)
    mae = models.FloatField()
    mse = models.FloatField()
    rmse = models.FloatField()
    r2 = models.FloatField(null=True, blank=True)
    sample_count = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["model_artifact", "split"], name="unique_artifact_split")
        ]

    def __str__(self) -> str:
        return f"{self.model_artifact.algorithm}/{self.split}: MAE={self.mae:.2f}"
