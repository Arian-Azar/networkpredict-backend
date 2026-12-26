from django.db.models import Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import viewsets
from rest_framework.generics import ListAPIView
from rest_framework.permissions import IsAuthenticated

from apps.accounts.permissions import IsAdmin, IsAnalystOrAdminForWriteElseReadOnly
from apps.common.exceptions import Conflict
from apps.common.pagination import SeriesPagination
from apps.common.params import datetime_param, int_param, window_param
from apps.datasets.models import TrafficRecord
from apps.datasets.serializers import TrafficRecordSerializer

from .models import Network
from .serializers import NetworkSerializer

ORDERINGS = ("name", "-name", "created_at", "-created_at")


@extend_schema_view(
    list=extend_schema(
        parameters=[
            OpenApiParameter("search", str),
            OpenApiParameter("ordering", str, enum=list(ORDERINGS)),
        ]
    )
)
class NetworkViewSet(viewsets.ModelViewSet):
    queryset = Network.objects.all()
    serializer_class = NetworkSerializer
    permission_classes = [IsAnalystOrAdminForWriteElseReadOnly]

    def get_permissions(self):
        if self.action == "destroy":
            return [IsAuthenticated(), IsAdmin()]
        return super().get_permissions()

    def get_queryset(self):
        queryset = super().get_queryset()
        search = self.request.query_params.get("search")
        if search:
            queryset = queryset.filter(Q(name__icontains=search) | Q(identifier__icontains=search))
        ordering = self.request.query_params.get("ordering")
        return queryset.order_by(ordering if ordering in ORDERINGS else "name", "id")

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def perform_destroy(self, instance):
        if instance.traffic_records.exists() or instance.experiments.exists():
            raise Conflict("This network has traffic history or experiments. Deactivate it instead.")
        instance.delete()


@extend_schema(
    parameters=[
        OpenApiParameter("start", str),
        OpenApiParameter("end", str),
        OpenApiParameter("window", str, description="24h, 7d or 30d ending at the newest record."),
        OpenApiParameter("dataset", str, description="Dataset id, or `latest`."),
    ]
)
class NetworkTrafficListView(ListAPIView):
    """Traffic history of one network in chronological order."""

    serializer_class = TrafficRecordSerializer
    pagination_class = SeriesPagination

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return TrafficRecord.objects.none()
        network = get_object_or_404(Network, pk=self.kwargs["network_id"])
        params = self.request.query_params
        queryset = network.traffic_records.all()

        if params.get("dataset") == "latest":
            newest = queryset.order_by("-timestamp", "-dataset_id").first()
            queryset = queryset.filter(dataset_id=newest.dataset_id) if newest else queryset
        elif (dataset := int_param(params, "dataset")) is not None:
            queryset = queryset.filter(dataset_id=dataset)

        if start := datetime_param(params, "start"):
            queryset = queryset.filter(timestamp__gte=start)
        if end := datetime_param(params, "end"):
            queryset = queryset.filter(timestamp__lte=end)
        if window := window_param(params):
            newest = queryset.order_by("-timestamp").first()
            if newest:
                queryset = queryset.filter(timestamp__gt=newest.timestamp - window)
        return queryset.order_by("timestamp", "id")
