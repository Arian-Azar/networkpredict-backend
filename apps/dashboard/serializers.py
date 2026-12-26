from rest_framework import serializers


class ExperimentReferenceSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    completed_at = serializers.DateTimeField(allow_null=True)


class SummarySerializer(serializers.Serializer):
    dataset = serializers.IntegerField(allow_null=True)
    total_networks = serializers.IntegerField()
    active_networks = serializers.IntegerField()
    latest_traffic_bytes = serializers.IntegerField(allow_null=True)
    average_bandwidth_mbps = serializers.FloatField(allow_null=True)
    peak_bandwidth_mbps = serializers.FloatField(allow_null=True)
    latest_forecast_mbps = serializers.FloatField(allow_null=True)
    open_alerts = serializers.IntegerField()
    latest_completed_experiment = ExperimentReferenceSerializer(allow_null=True)


class TrafficPointSerializer(serializers.Serializer):
    timestamp = serializers.DateTimeField()
    bytes_in = serializers.IntegerField()
    bytes_out = serializers.IntegerField()


class TrafficSeriesSerializer(serializers.Serializer):
    dataset = serializers.IntegerField(allow_null=True)
    truncated = serializers.BooleanField()
    points = TrafficPointSerializer(many=True)


class ForecastPointSerializer(serializers.Serializer):
    target_timestamp = serializers.DateTimeField()
    predicted_mbps = serializers.FloatField()
    actual_mbps = serializers.FloatField(allow_null=True)


class ForecastSeriesSerializer(serializers.Serializer):
    points = ForecastPointSerializer(many=True)
    detail = serializers.CharField(required=False)


class ModelScoreSerializer(serializers.Serializer):
    algorithm = serializers.CharField()
    mae = serializers.FloatField()
    mse = serializers.FloatField()
    rmse = serializers.FloatField()
    r2 = serializers.FloatField(allow_null=True)


class ModelComparisonSerializer(serializers.Serializer):
    experiment = serializers.IntegerField(allow_null=True)
    split = serializers.CharField()
    results = ModelScoreSerializer(many=True)
