from rest_framework import serializers

from apps.ml_pipeline.models import MLExperiment, ModelArtifact
from apps.networks.models import Network

from .models import Prediction


def utilization(mbps: float, threshold) -> float | None:
    return round(mbps / float(threshold) * 100, 2) if threshold else None


class PredictionSerializer(serializers.ModelSerializer):
    network_name = serializers.CharField(source="network.name", read_only=True)
    algorithm = serializers.CharField(source="model_artifact.algorithm", read_only=True)
    threshold_mbps = serializers.FloatField(source="network.capacity_threshold_mbps", read_only=True, allow_null=True)
    utilization_percent = serializers.SerializerMethodField()

    class Meta:
        model = Prediction
        fields = [
            "id",
            "network",
            "network_name",
            "model_artifact",
            "algorithm",
            "forecast_origin",
            "target_timestamp",
            "horizon_minutes",
            "predicted_value_bytes",
            "predicted_mbps",
            "actual_value_bytes",
            "actual_mbps",
            "threshold_mbps",
            "utilization_percent",
            "created_at",
        ]
        read_only_fields = fields

    def get_utilization_percent(self, prediction) -> float | None:
        return utilization(prediction.predicted_mbps, prediction.network.capacity_threshold_mbps)


class ForecastSerializer(serializers.Serializer):
    model_artifact = serializers.PrimaryKeyRelatedField(
        queryset=ModelArtifact.objects.select_related("experiment__dataset", "experiment__network")
    )
    network = serializers.PrimaryKeyRelatedField(queryset=Network.objects.all())
    horizon_minutes = serializers.IntegerField(min_value=1, max_value=1440)
    forecast_origin = serializers.DateTimeField(required=False)


class ForecastPathSerializer(serializers.Serializer):
    experiment = serializers.PrimaryKeyRelatedField(queryset=MLExperiment.objects.select_related("dataset"))
    network = serializers.PrimaryKeyRelatedField(queryset=Network.objects.all())
    algorithm = serializers.ChoiceField(choices=[*ModelArtifact.Algorithm.choices, ("best", "Best")], default="best")
    forecast_origin = serializers.DateTimeField(required=False)
