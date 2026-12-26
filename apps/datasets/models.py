from django.conf import settings
from django.db import models

from apps.networks.models import Network


class Dataset(models.Model):


    class SourceType(models.TextChoices):
        SYNTHETIC = "synthetic", "Synthetic"
        CESNET = "cesnet", "CESNET"
        CSV_UPLOAD = "csv_upload", "CSV upload"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        VALIDATED = "validated", "Validated"
        IMPORTED = "imported", "Imported"
        FAILED = "failed", "Failed"

    name = models.CharField(max_length=255)
    source_type = models.CharField(max_length=20, choices=SourceType.choices)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    file_reference = models.CharField(max_length=500, blank=True)
    row_count = models.PositiveIntegerField(null=True, blank=True)
    aggregation_interval_seconds = models.PositiveIntegerField(
        help_text=(
            "Duration each TrafficRecord row represents, e.g. 60/300/3600. "
            "Required to convert bytes to Mbps correctly (Section 9/10)."
        )
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="datasets_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    imported_at = models.DateTimeField(null=True, blank=True)
    error_summary = models.TextField(blank=True)
    import_source = models.JSONField(default=dict, blank=True)
    import_summary = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.name} ({self.source_type})"


class TrafficRecord(models.Model):

    class SourceLabel(models.TextChoices):
        SYNTHETIC = "synthetic", "Synthetic"
        CESNET = "cesnet", "CESNET"
        CSV_UPLOAD = "csv_upload", "CSV upload"

    dataset = models.ForeignKey(Dataset, on_delete=models.CASCADE, related_name="traffic_records")
    network = models.ForeignKey(Network, on_delete=models.CASCADE, related_name="traffic_records")
    timestamp = models.DateTimeField()
    bytes_in = models.BigIntegerField()
    bytes_out = models.BigIntegerField()
    packets = models.BigIntegerField(null=True, blank=True)
    flows = models.BigIntegerField(null=True, blank=True)
    source_label = models.CharField(max_length=20, choices=SourceLabel.choices)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["dataset", "network", "timestamp"],
                name="unique_dataset_network_timestamp",
            )
        ]
        indexes = [
            models.Index(fields=["network", "timestamp"]),
            models.Index(fields=["dataset", "timestamp"]),
        ]
        ordering = ["timestamp"]

    def __str__(self) -> str:
        return f"{self.network_id} @ {self.timestamp.isoformat()}"
