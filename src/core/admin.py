from django.contrib import admin

from .models import RuntimeSetting


@admin.register(RuntimeSetting)
class RuntimeSettingAdmin(admin.ModelAdmin):
    list_display = ("id", "demo_time_enabled", "demo_now", "updated_by", "updated_at")
