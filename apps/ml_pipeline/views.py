from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.accounts.permissions import IsAnalystOrAdminForWriteElseReadOnly
from apps.common.params import choice_param, datetime_param, int_param

from .models import MLExperiment
from .serializers import MLExperimentSerializer, ModelArtifactSerializer
from .services.model_selection import comparison_table


@extend_schema_view(
    list=extend_schema(
        parameters=[
            OpenApiParameter("status", str, enum=MLExperiment.Status.values),
            OpenApiParameter("dataset", int),
            OpenApiParameter("network", int),
            OpenApiParameter("start", str),
        ]
    )
)
class MLExperimentViewSet(
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.ListModelMixin,
    viewsets.GenericViewSet,
):
    """
    No update or delete: an experiment is an immutable record of one training
    run, so earlier results are never overwritten.
    """

    queryset = MLExperiment.objects.select_related("dataset", "network").prefetch_related(
        "artifacts__evaluations", "artifacts__experiment__dataset"
    )
    serializer_class = MLExperimentSerializer
    permission_classes = [IsAnalystOrAdminForWriteElseReadOnly]

    def get_queryset(self):
        queryset = super().get_queryset()
        params = self.request.query_params
        if value := choice_param(params, "status", MLExperiment.Status.values):
            queryset = queryset.filter(status=value)
        for name in ("dataset", "network"):
            if (identifier := int_param(params, name)) is not None:
                queryset = queryset.filter(**{f"{name}_id": identifier})
        if start := datetime_param(params, "start"):
            queryset = queryset.filter(created_at__gte=start)
        return queryset.order_by("-created_at", "-id")

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @extend_schema(responses={200: {"type": "object"}})
    @action(detail=True, methods=["get"])
    def evaluation(self, request, pk=None):
        experiment = self.get_object()
        return Response(
            {
                "experiment_id": experiment.id,
                "status": experiment.status,
                "comparison": comparison_table(experiment),
            }
        )

    @extend_schema(responses={200: {"type": "object"}})
    @action(detail=True, methods=["get"])
    def results(self, request, pk=None):
        experiment = self.get_object()
        samples = experiment.split_boundaries

        def counted(splits):
            return {
                split: {**metrics, "sample_count": samples.get(f"{split}_rows")} for split, metrics in splits.items()
            }

        baselines = experiment.baseline_metrics
        nested = any(key.isdigit() for key in baselines)
        return Response(
            {
                "experiment_id": experiment.id,
                "status": experiment.status,
                "baseline_metrics": counted(
                    baselines[min(baselines, key=int)] if nested else baselines
                ),
                "baseline_metrics_by_horizon": (
                    {key: counted(value) for key, value in baselines.items()} if nested else {}
                ),
                "models": ModelArtifactSerializer(experiment.artifacts.all(), many=True).data,
            }
        )

    @extend_schema(responses=ModelArtifactSerializer(many=True))
    @action(detail=True, methods=["get"], pagination_class=None)
    def models(self, request, pk=None):
        return Response(ModelArtifactSerializer(self.get_object().artifacts.all(), many=True).data)

    @extend_schema(responses={200: {"type": "object"}})
    @action(detail=True, methods=["get"], url_path="walk-forward", pagination_class=None)
    def walk_forward(self, request, pk=None):
        experiment = self.get_object()
        return Response(
            experiment.walk_forward
            or {"status": experiment.status, "folds": experiment.walk_forward_folds, "results": []}
        )
