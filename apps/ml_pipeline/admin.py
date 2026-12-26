from django.contrib import admin

from .models import MLExperiment, ModelArtifact, ModelEvaluation


class ModelArtifactInline(admin.TabularInline):
    model = ModelArtifact
    extra = 0
    readonly_fields = ("algorithm", "file_path", "created_at")


@admin.register(MLExperiment)
class MLExperimentAdmin(admin.ModelAdmin):
    list_display = ("id", "dataset", "network", "status", "created_at", "completed_at")
    list_filter = ("status",)
    inlines = [ModelArtifactInline]


@admin.register(ModelEvaluation)
class ModelEvaluationAdmin(admin.ModelAdmin):
    list_display = ("model_artifact", "split", "mae", "rmse", "r2")
    list_filter = ("split",)
