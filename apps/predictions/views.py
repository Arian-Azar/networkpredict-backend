from django.db import transaction
import math

from django.db.models import Avg, Count, F
from django.db.models.functions import Abs, Power
from drf_spectacular.utils import OpenApiExample, OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.accounts.permissions import IsAnalystOrAdminForWriteElseReadOnly
from apps.common.params import choice_param, datetime_param, int_param
from apps.ml_pipeline.models import ModelArtifact

from .models import Prediction
from .serializers import ForecastSerializer, PredictionSerializer, ForecastPathSerializer
from .services import ForecastError, create_forecast

FILTERS = [
    OpenApiParameter("network", int),
    OpenApiParameter("model_artifact", int),
    OpenApiParameter("algorithm", str, enum=ModelArtifact.Algorithm.values),
    OpenApiParameter("has_actual", bool),
    OpenApiParameter("start", str),
]


@extend_schema_view(list=extend_schema(parameters=FILTERS))
class PredictionViewSet(mixins.RetrieveModelMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = Prediction.objects.select_related("network", "model_artifact")
    serializer_class = PredictionSerializer
    permission_classes = [IsAnalystOrAdminForWriteElseReadOnly]

    def get_queryset(self):
        queryset = super().get_queryset()
        params = self.request.query_params
        for name in ("network", "model_artifact"):
            if (identifier := int_param(params, name)) is not None:
                queryset = queryset.filter(**{f"{name}_id": identifier})
        if algorithm := choice_param(params, "algorithm", ModelArtifact.Algorithm.values):
            queryset = queryset.filter(model_artifact__algorithm=algorithm)
        if has_actual := choice_param(params, "has_actual", ("true", "false")):
            queryset = queryset.filter(actual_value_bytes__isnull=has_actual == "false")
        if start := datetime_param(params, "start"):
            queryset = queryset.filter(target_timestamp__gte=start)
        return queryset.order_by("-target_timestamp", "-id")

    @extend_schema(
        request=ForecastSerializer,
        responses={200: PredictionSerializer, 201: PredictionSerializer},
        examples=[
            OpenApiExample(
                "Next interval",
                value={"model_artifact": 3, "network": 1, "horizon_minutes": 60},
                request_only=True,
            )
        ],
    )
    @action(detail=False, methods=["post"])
    def forecast(self, request):
        serializer = ForecastSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            prediction, created = create_forecast(
                data["model_artifact"],
                data["network"],
                data["horizon_minutes"],
                request.user,
                data.get("forecast_origin"),
            )
        except ForecastError as error:
            raise ValidationError({error.field: [str(error)]}) from error
        except FileNotFoundError as error:
            raise ValidationError({"model_artifact": ["The stored model file is missing."]}) from error
        code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
        return Response(PredictionSerializer(prediction).data, status=code)

    @extend_schema(parameters=FILTERS, responses={200: {"type": "object"}})
    @action(detail=False, methods=["get"], pagination_class=None)
    def compare(self, request):
        measured = self.get_queryset().filter(actual_mbps__isnull=False)
        error = F("predicted_mbps") - F("actual_mbps")
        groups = (
            measured.order_by()
            .values("model_artifact_id", "model_artifact__algorithm", "network_id")
            .annotate(count=Count("id"), mae=Avg(Abs(error)), mse=Avg(Power(error, 2)))
            .order_by("mse")
        )
        return Response(
            {
                "unit": "mbps",
                "results": [
                    {
                        "model_artifact": group["model_artifact_id"],
                        "algorithm": group["model_artifact__algorithm"],
                        "network": group["network_id"],
                        "count": group["count"],
                        "mae": group["mae"],
                        "rmse": math.sqrt(group["mse"]),
                    }
                    for group in groups
                ],
            }
        )

    @extend_schema(request=ForecastPathSerializer, responses={200: {"type": "object"}})
    @action(detail=False, methods=["post"], url_path="forecast-path")
    def forecast_path(self, request):
        serializer = ForecastPathSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        artifacts = data["experiment"].artifacts.order_by("horizon_intervals").prefetch_related("evaluations")
        if data["algorithm"] == "best":
            best = {}
            for artifact in artifacts:
                score = next((e.rmse for e in artifact.evaluations.all() if e.split == "validation"), None)
                current = best.get(artifact.horizon_intervals)
                if score is not None and (current is None or score < current[0]):
                    best[artifact.horizon_intervals] = (score, artifact)
            artifacts = [best[horizon][1] for horizon in sorted(best)]
        else:
            artifacts = artifacts.filter(algorithm=data["algorithm"])
        if not artifacts:
            raise ValidationError({"experiment": ["This experiment has no model for that algorithm."]})
        interval = data["experiment"].dataset.aggregation_interval_seconds
        origin = data.get("forecast_origin")
        path = []
        try:
            with transaction.atomic():
                for artifact in artifacts:
                    prediction, _ = create_forecast(
                        artifact,
                        data["network"],
                        interval * artifact.horizon_intervals // 60,
                        request.user,
                        origin,
                    )
                    origin = prediction.forecast_origin
                    path.append(PredictionSerializer(prediction).data)
        except ForecastError as error:
            raise ValidationError({error.field: [str(error)]}) from error
        except FileNotFoundError as error:
            raise ValidationError({"experiment": ["A stored model file is missing."]}) from error
        return Response(
            {"forecast_origin": origin, "threshold_mbps": path[0]["threshold_mbps"], "path": path}
        )

