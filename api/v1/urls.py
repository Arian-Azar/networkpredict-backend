from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    path("auth/", include("apps.accounts.urls")),
    path("networks/", include("apps.networks.urls")),
    path("datasets/", include("apps.datasets.urls")),
    path("experiments/", include("apps.ml_pipeline.urls")),
    path("predictions/", include("apps.predictions.urls")),
    path("alerts/", include("apps.alerts.urls")),
    path("dashboard/", include("apps.dashboard.urls")),
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
]
