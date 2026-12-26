from django.conf import settings
from django.db import models


class Network(models.Model):
    """
    Any monitored traffic-reporting entity: an administratively defined
    network link, or, for CESNET imports, a reported institution or
    interface (Section 8 of the proposal). A Dataset is deliberately not
    foreign-keyed to a single Network; that relationship is expressed
    through TrafficRecord instead (Section 10).
    """

    name = models.CharField(max_length=255, unique=True)
    description = models.TextField(blank=True)
    identifier = models.CharField(max_length=100, blank=True)
    is_active = models.BooleanField(default=True)
    capacity_threshold_mbps = models.DecimalField(
        max_digits=12, decimal_places=3, null=True, blank=True
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="networks_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name
