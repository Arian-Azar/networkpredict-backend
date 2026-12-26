from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import MLExperimentViewSet

app_name = "ml_pipeline"

router = DefaultRouter()
router.register("", MLExperimentViewSet, basename="experiment")

urlpatterns = [
    path("", include(router.urls)),
]
