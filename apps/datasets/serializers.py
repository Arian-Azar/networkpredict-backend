from datetime import timedelta

from rest_framework import serializers
from rest_framework.exceptions import ErrorDetail

from apps.networks.models import Network

from .models import Dataset, TrafficRecord


class DatasetSerializer(serializers.ModelSerializer):
    created_by_name = serializers.CharField(source="created_by.username", read_only=True, default=None)
    has_file = serializers.SerializerMethodField()
    import_queued = serializers.SerializerMethodField()

    class Meta:
        model = Dataset
        fields = [
            "id",
            "name",
            "source_type",
            "status",
            "row_count",
            "aggregation_interval_seconds",
            "created_by",
            "created_by_name",
            "created_at",
            "imported_at",
            "error_summary",
            "has_file",
            "import_queued",
        ]
        read_only_fields = [
            "id",
            "status",
            "row_count",
            "created_by",
            "created_at",
            "imported_at",
            "error_summary",
        ]
        extra_kwargs = {"aggregation_interval_seconds": {"min_value": 1, "max_value": 86400}}

    def get_has_file(self, dataset) -> bool:
        return bool(dataset.file_reference)

    def get_import_queued(self, dataset) -> bool:
        return bool(dataset.import_source)

    def validate(self, attrs):
        if self.instance and self.instance.traffic_records.exists():
            for field in ("source_type", "aggregation_interval_seconds"):
                if field in attrs and attrs[field] != getattr(self.instance, field):
                    raise serializers.ValidationError({field: ["Cannot change after data is imported."]})
        return attrs


class TrafficRecordSerializer(serializers.ModelSerializer):
    class Meta:
        model = TrafficRecord
        fields = [
            "id",
            "dataset",
            "network",
            "timestamp",
            "bytes_in",
            "bytes_out",
            "packets",
            "flows",
            "source_label",
        ]
        read_only_fields = fields


class GenerateSyntheticSerializer(serializers.Serializer):
    network = serializers.PrimaryKeyRelatedField(queryset=Network.objects.all())
    start = serializers.DateTimeField()
    end = serializers.DateTimeField()
    interval_seconds = serializers.IntegerField(min_value=1, max_value=86400)
    seed = serializers.IntegerField(min_value=0, max_value=2**31 - 1)
    include_spikes = serializers.BooleanField(default=True)

    def validate(self, attrs):
        if attrs["end"] <= attrs["start"]:
            raise serializers.ValidationError({"end": ["Must be after start."]})
        if attrs["end"] - attrs["start"] > timedelta(days=366):
            raise serializers.ValidationError({"end": ["The range cannot exceed 366 days."]})
        if not attrs["network"].is_active:
            raise serializers.ValidationError(
                {"network": [ErrorDetail("The selected network is inactive.", code="network_inactive")]}
            )
        return attrs


class GenerateSyntheticDatasetSerializer(serializers.Serializer):
    """
    Request body for creating a synthetic dataset on EXISTING networks.

    Networks are never created here: every id in `network_ids` must already
    exist, be active, and is validated against the database.
    """

    name = serializers.CharField(max_length=255)
    network_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        allow_empty=False,
        max_length=20,
        help_text="IDs of existing, active networks. Must be unique.",
    )
    duration_days = serializers.IntegerField(min_value=2, max_value=365)
    aggregation_interval_seconds = serializers.IntegerField(min_value=60, max_value=86400)
    random_seed = serializers.IntegerField(min_value=0, max_value=2**31 - 1)
    include_traffic_spikes = serializers.BooleanField(default=True)
    end = serializers.DateTimeField(
        required=False,
        help_text="Exclusive end of the generated window. Defaults to now, floored to the interval.",
    )

    def to_internal_value(self, data):
        # The old field used to create `synthetic-net-N` networks silently,
        # so refuse it loudly instead of ignoring it.
        if "network_count" in data or "number_of_networks" in data:
            raise serializers.ValidationError(
                {"network_ids": ["The network count was removed. Send `network_ids` of existing networks."]}
            )
        return super().to_internal_value(data)

    def validate_network_ids(self, value):
        if len(set(value)) != len(value):
            raise serializers.ValidationError("Network ids must be unique.")
        return value

    def validate(self, attrs):
        ids = attrs["network_ids"]
        found = {network.id: network for network in Network.objects.filter(id__in=ids)}
        missing = [network_id for network_id in ids if network_id not in found]
        if missing:
            raise serializers.ValidationError(
                {
                    "network_ids": [
                        ErrorDetail(
                            f"Networks not found: {', '.join(map(str, missing))}.", code="network_not_found"
                        )
                    ]
                }
            )
        inactive = [network.name for network in found.values() if not network.is_active]
        if inactive:
            raise serializers.ValidationError(
                {
                    "network_ids": [
                        ErrorDetail(
                            f"Inactive networks cannot be used for generation: {', '.join(inactive)}.",
                            code="network_inactive",
                        )
                    ]
                }
            )
        # Keep the caller's order so per-network results line up with the request.
        attrs["networks"] = [found[network_id] for network_id in ids]
        return attrs


class SyntheticNetworkResultSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    records_created = serializers.IntegerField()


class SyntheticGenerationResultSerializer(serializers.Serializer):
    """Response of `datasets/generate-synthetic/` (documentation only)."""

    dataset_id = serializers.IntegerField()
    status = serializers.CharField()
    networks = SyntheticNetworkResultSerializer(many=True)
    total_records_created = serializers.IntegerField()
    total_records = serializers.IntegerField(help_text="The dataset's row_count after generation.")
    duration_days = serializers.IntegerField()
    aggregation_interval_seconds = serializers.IntegerField()
    random_seed = serializers.IntegerField()
    include_traffic_spikes = serializers.BooleanField()
    start = serializers.DateTimeField()
    end = serializers.DateTimeField()
    dataset = DatasetSerializer()


class CsvUploadDatasetSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255)
    aggregation_interval_seconds = serializers.IntegerField(min_value=1, max_value=86400)
    file = serializers.FileField()


class ImportCesnetSerializer(serializers.Serializer):
    file_path = serializers.CharField(
        required=False, help_text="Path relative to the configured CESNET source directory."
    )
    times_path = serializers.CharField(required=False, help_text="CESNET id_time lookup table.")
