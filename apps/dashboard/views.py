from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.alerts.models import Alert
from apps.alerts.serializers import AlertSerializer
from apps.common.params import datetime_param, int_param, window_param

from . import services
from .serializers import (
    ForecastSeriesSerializer,
    ModelComparisonSerializer,
    SummarySerializer,
    TrafficSeriesSerializer,
)

NETWORK = OpenApiParameter("network", int)
WINDOW = OpenApiParameter("window", str, enum=["24h", "7d", "30d"])


class SummaryView(APIView):
    @extend_schema(parameters=[NETWORK, WINDOW], responses=SummarySerializer)
    def get(self, request):
        params = request.query_params
        return Response(services.summary(int_param(params, "network"), window_param(params)))


class TrafficView(APIView):
    @extend_schema(parameters=[NETWORK, WINDOW], responses=TrafficSeriesSerializer)
    def get(self, request):
        params = request.query_params
        return Response(services.traffic(int_param(params, "network"), window_param(params)))


class ForecastView(APIView):
    @extend_schema(parameters=[NETWORK, WINDOW], responses=ForecastSeriesSerializer)
    def get(self, request):
        params = request.query_params
        return Response(services.forecast(int_param(params, "network"), window_param(params)))


class ModelComparisonView(APIView):
    @extend_schema(parameters=[NETWORK], responses=ModelComparisonSerializer)
    def get(self, request):
        return Response(services.model_comparison(int_param(request.query_params, "network")))


class RecentAlertsView(APIView):
    @extend_schema(parameters=[NETWORK, OpenApiParameter("start", str)], responses=AlertSerializer(many=True))
    def get(self, request):
        alerts = Alert.objects.select_related("network", "acknowledged_by", "resolved_by")
        if (network := int_param(request.query_params, "network")) is not None:
            alerts = alerts.filter(network_id=network)
        if start := datetime_param(request.query_params, "start"):
            alerts = alerts.filter(created_at__gte=start)
        return Response(AlertSerializer(alerts.order_by("-created_at", "-id")[:10], many=True).data)
