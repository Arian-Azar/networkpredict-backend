from rest_framework import serializers

from .models import Network


class NetworkSerializer(serializers.ModelSerializer):
    class Meta:
        model = Network
        fields = [
            "id",
            "name",
            "identifier",
            "description",
            "capacity_threshold_mbps",
            "is_active",
            "created_by",
            "created_at",
        ]
        read_only_fields = ["id", "created_by", "created_at"]
        extra_kwargs = {"description": {"max_length": 1000}}

    def validate_capacity_threshold_mbps(self, value):
        if value is not None and value <= 0:
            raise serializers.ValidationError("Capacity must be greater than zero.")
        return value
