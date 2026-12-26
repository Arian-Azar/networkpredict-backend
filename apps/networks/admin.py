from django.contrib import admin

from .models import Network


@admin.register(Network)
class NetworkAdmin(admin.ModelAdmin):
    list_display = ("name", "capacity_threshold_mbps", "created_by", "created_at")
    search_fields = ("name",)
