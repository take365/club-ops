from django.contrib import admin

from .models import AuditLog


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("event_type", "target_table", "target_id", "business_date", "operated_by", "operated_at")
    list_filter = ("event_type", "business_date")
    search_fields = ("target_table", "reason")

