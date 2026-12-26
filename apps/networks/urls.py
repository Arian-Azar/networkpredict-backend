from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import NetworkTrafficListView, NetworkViewSet

app_name = "networks"

router = DefaultRouter()
router.register("", NetworkViewSet, basename="network")

urlpatterns = [
    path("<int:network_id>/traffic/", NetworkTrafficListView.as_view(), name="network-traffic"),
    path("", include(router.urls)),
]
