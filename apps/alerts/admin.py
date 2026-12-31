from django.contrib import admin

from .models import Alert


@admin.register(Alert)
class AlertAdmin(admin.ModelAdmin):
    list_display = ["id", "network", "severity", "status", "triggered_mbps", "created_at"]
    list_select_related = ["network"]
    list_filter = ["severity", "status"]
#This