from rest_framework import serializers

from apps.datasets.models import Dataset

from .models import MLExperiment, ModelArtifact, ModelEvaluation

MIN_TRAINING_ROWS = 74

HYPERPARAMETER_LIMITS = {
    "linear_regression": {},
    "random_forest": {"n_estimators": (1, 500), "max_depth": (1, 50)},
    "gradient_boosting": {"n_estimators": (1, 500), "max_depth": (1, 10), "learning_rate": (0.001, 1.0)},
}


class ModelEvaluationSerializer(serializers.ModelSerializer):
    class Meta:
        model = ModelEvaluation
        fields = ["split", "mae", "mse", "rmse", "r2", "sample_count"]


class ModelArtifactSerializer(serializers.ModelSerializer):
    evaluations = ModelEvaluationSerializer(many=True, read_only=True)
    horizon_minutes = serializers.SerializerMethodField()

    class Meta:
        model = ModelArtifact
        fields = [
            "id",
            "algorithm",
            "horizon_minutes",
            "horizon_intervals",
            "feature_schema",
            "parameters",
            "metadata",
            "created_at",
            "evaluations",
        ]

    def get_horizon_minutes(self, artifact) -> int:
        interval = artifact.metadata.get("aggregation_interval_seconds")
        return (interval or artifact.experiment.dataset.aggregation_interval_seconds) * artifact.horizon_intervals // 60


class MLExperimentSerializer(serializers.ModelSerializer):
    artifacts = ModelArtifactSerializer(many=True, read_only=True)
    dataset_name = serializers.CharField(source="dataset.name", read_only=True)
    network_name = serializers.CharField(source="network.name", read_only=True)
    error_message = serializers.CharField(source="failure_reason", read_only=True)
    preprocessing_config = serializers.SerializerMethodField()
    horizons = serializers.ListField(
        child=serializers.IntegerField(min_value=1, max_value=24), max_length=12, required=False
    )
    walk_forward_folds = serializers.IntegerField(min_value=0, max_value=10, required=False)

    class Meta:
        model = MLExperiment
        fields = [
            "id",
            "dataset",
            "dataset_name",
            "network",
            "network_name",
            "status",
            "random_seed",
            "horizons",
            "walk_forward_folds",
            "feature_config",
            "preprocessing_config",
            "split_boundaries",
            "baseline_metrics",
            "failure_reason",
            "error_message",
            "attempt_count",
            "created_by",
            "created_at",
            "started_at",
            "completed_at",
            "artifacts",
        ]
        read_only_fields = [
            "id",
            "status",
            "split_boundaries",
            "baseline_metrics",
            "failure_reason",
            "attempt_count",
            "created_by",
            "created_at",
            "started_at",
            "completed_at",
        ]
        extra_kwargs = {"random_seed": {"max_value": 2**31 - 1}}

    def get_preprocessing_config(self, experiment) -> dict | None:
        return experiment.feature_config.get("preprocessing_stats")

    def validate_feature_config(self, value):
        overrides = value.get("hyperparameters", {}) if isinstance(value, dict) else None
        if not isinstance(overrides, dict):
            raise serializers.ValidationError("Expected an object with a hyperparameters object.")
        for algorithm, parameters in overrides.items():
            limits = HYPERPARAMETER_LIMITS.get(algorithm)
            if limits is None or not isinstance(parameters, dict):
                raise serializers.ValidationError(f"Unsupported algorithm: {algorithm}.")
            for name, number in parameters.items():
                bounds = limits.get(name)
                expected = (int, float) if name == "learning_rate" else int
                if (
                    bounds is None
                    or isinstance(number, bool)
                    or not isinstance(number, expected)
                    or not bounds[0] <= number <= bounds[1]
                ):
                    raise serializers.ValidationError(f"Unsupported value for {algorithm}.{name}.")
        return value

    def validate(self, attrs):
        dataset, network = attrs["dataset"], attrs["network"]
        if dataset.status != Dataset.Status.IMPORTED:
            raise serializers.ValidationError({"dataset": ["The dataset has not been imported."]})
        rows = dataset.traffic_records.filter(network=network).count()
        if rows == 0:
            raise serializers.ValidationError({"network": ["This network has no data in the dataset."]})
        if rows < MIN_TRAINING_ROWS:
            raise serializers.ValidationError(
                {"network": [f"At least {MIN_TRAINING_ROWS} observations are required; found {rows}."]}
            )
        return attrs

    def create(self, validated_data):
        overrides = validated_data.pop("feature_config", {}).get("hyperparameters", {})
        return super().create(
            {
                **validated_data,
                "horizons": sorted(set(validated_data.get("horizons") or [1])),
                "feature_config": {"hyperparameters": overrides},
                "status": MLExperiment.Status.QUEUED,
            }
        )
