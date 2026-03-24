from django.contrib import admin

from .models import UserAIAssistantSetting


@admin.register(UserAIAssistantSetting)
class UserAIAssistantSettingAdmin(admin.ModelAdmin):
    list_display = ("user", "voice_input_enabled", "speech_synthesis_enabled", "llm_model", "updated_at")
    search_fields = ("user__username",)

