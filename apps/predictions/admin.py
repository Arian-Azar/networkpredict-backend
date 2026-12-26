from django.contrib import admin

from .models import Prediction


@admin.register(Prediction)
class PredictionAdmin(admin.ModelAdmin):
    list_display = ["id", "network", "model_artifact", "target_timestamp", "predicted_mbps", "actual_mbps"]
    list_select_related = ["network", "model_artifact"]
    list_filter = ["network"]
