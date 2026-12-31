from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.accounts.permissions import IsAnalystOrAdminForWriteElseReadOnly
from apps.common.params import choice_param, datetime_param, int_param

from .models import Alert
from .serializers import AlertSerializer
from .services import transition

#This
@extend_schema_view(
    list=extend_schema(
        parameters=[
            OpenApiParameter("status", str, enum=Alert.Status.values),
            OpenApiParameter("severity", str, enum=Alert.Severity.values),
            OpenApiParameter("network", int),
            OpenApiParameter("start", str),
        ]
    )
)
class AlertViewSet(mixins.RetrieveModelMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = Alert.objects.select_related("network", "acknowledged_by", "resolved_by")
    serializer_class = AlertSerializer
    permission_classes = [IsAnalystOrAdminForWriteElseReadOnly]

    def get_queryset(self):
        queryset = super().get_queryset()
        params = self.request.query_params
        if value := choice_param(params, "status", Alert.Status.values):
            queryset = queryset.filter(status=value)
        if value := choice_param(params, "severity", Alert.Severity.values):
            queryset = queryset.filter(severity=value)
        if (network := int_param(params, "network")) is not None:
            queryset = queryset.filter(network_id=network)
        if start := datetime_param(params, "start"):
            queryset = queryset.filter(created_at__gte=start)
        return queryset.order_by("-created_at", "-id")

    def _transition(self, target):
        alert = self.get_object()
        return Response(AlertSerializer(transition(alert.pk, target, self.request.user)).data)

    @extend_schema(request=None, responses=AlertSerializer)
    @action(detail=True, methods=["post"])
    def acknowledge(self, request, pk=None):
        return self._transition(Alert.Status.ACKNOWLEDGED)

    @extend_schema(request=None, responses=AlertSerializer)
    @action(detail=True, methods=["post"])
    def resolve(self, request, pk=None):
        return self._transition(Alert.Status.RESOLVED)
