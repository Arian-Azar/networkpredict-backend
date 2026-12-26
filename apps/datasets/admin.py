from django.contrib import admin

from .models import Dataset, TrafficRecord


@admin.register(Dataset)
class DatasetAdmin(admin.ModelAdmin):
    list_display = ("name", "source_type", "status", "row_count", "created_at")
    list_filter = ("source_type", "status")


@admin.register(TrafficRecord)
class TrafficRecordAdmin(admin.ModelAdmin):
    list_display = ("network", "dataset", "timestamp", "bytes_in", "bytes_out", "source_label")
    list_filter = ("source_label",)
    date_hierarchy = "timestamp"
