from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("summary/", views.SummaryView.as_view(), name="summary"),
    path("traffic/", views.TrafficView.as_view(), name="traffic"),
    path("forecast/", views.ForecastView.as_view(), name="forecast"),
    path("model-comparison/", views.ModelComparisonView.as_view(), name="model-comparison"),
    path("recent-alerts/", views.RecentAlertsView.as_view(), name="recent-alerts"),
]
