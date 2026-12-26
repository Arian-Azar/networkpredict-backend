from django.conf import settings
from django.db import models

from apps.ml_pipeline.models import ModelArtifact
from apps.networks.models import Network


class Prediction(models.Model):
    network = models.ForeignKey(Network, on_delete=models.PROTECT, related_name="predictions")
    model_artifact = models.ForeignKey(ModelArtifact, on_delete=models.PROTECT, related_name="predictions")
    forecast_origin = models.DateTimeField()
    horizon_minutes = models.PositiveIntegerField()
    target_timestamp = models.DateTimeField()
    predicted_value_bytes = models.BigIntegerField()
    predicted_mbps = models.FloatField()
    actual_value_bytes = models.BigIntegerField(null=True, blank=True)
    actual_mbps = models.FloatField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="predictions_created"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-target_timestamp", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["model_artifact", "forecast_origin"], name="unique_artifact_origin")
        ]
        indexes = [models.Index(fields=["network", "target_timestamp"])]

    def __str__(self) -> str:
        return f"Prediction {self.pk} for network {self.network_id}"
