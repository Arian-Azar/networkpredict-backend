from rest_framework import serializers

from .models import Alert

#This
class AlertSerializer(serializers.ModelSerializer):
    network_name = serializers.CharField(source="network.name", read_only=True)
    utilization_percent = serializers.SerializerMethodField()
    acknowledged_by_name = serializers.CharField(source="acknowledged_by.username", read_only=True, default=None)
    resolved_by_name = serializers.CharField(source="resolved_by.username", read_only=True, default=None)

    class Meta:
        model = Alert
        fields = [
            "id",
            "network",
            "network_name",
            "prediction",
            "target_timestamp",
            "threshold_mbps",
            "triggered_mbps",
            "utilization_percent",
            "severity",
            "status",
            "created_at",
            "acknowledged_by",
            "acknowledged_by_name",
            "acknowledged_at",
            "resolved_by",
            "resolved_by_name",
            "resolved_at",
        ]
        read_only_fields = fields

    def get_utilization_percent(self, alert) -> float:
        return round(alert.triggered_mbps / alert.threshold_mbps * 100, 2)
