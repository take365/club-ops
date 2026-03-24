from datetime import datetime, timedelta

from django.conf import settings
from django.utils import timezone

from .models import RuntimeSetting


class NowService:
    @classmethod
    def is_demo_allowed(cls):
        return settings.DEMO_TIME_ALLOWED

    @classmethod
    def get_runtime_setting(cls):
        runtime_setting, _created = RuntimeSetting.objects.get_or_create(
            pk=1,
            defaults={
                "demo_time_enabled": False,
                "demo_now": timezone.now(),
            },
        )
        return runtime_setting

    @classmethod
    def now(cls):
        if not cls.is_demo_allowed():
            return timezone.now()
        runtime_setting = cls.get_runtime_setting()
        if runtime_setting.demo_time_enabled and runtime_setting.demo_now:
            return runtime_setting.demo_now
        return timezone.now()

    @classmethod
    def is_demo_active(cls):
        return cls.is_demo_allowed() and cls.get_runtime_setting().demo_time_enabled

    @classmethod
    def localtime(cls, dt: datetime | None = None):
        return timezone.localtime(dt or cls.now())

    @classmethod
    def advance_demo_time(cls, *, minutes, operated_by):
        return cls.advance_demo_time_seconds(seconds=minutes * 60, operated_by=operated_by)

    @classmethod
    def advance_demo_time_seconds(cls, *, seconds, operated_by):
        if not cls.is_demo_allowed():
            raise RuntimeError("デモ時刻機能は無効です。")
        runtime_setting = cls.get_runtime_setting()
        base_time = runtime_setting.demo_now or timezone.now()
        runtime_setting.demo_time_enabled = True
        runtime_setting.demo_now = base_time + timedelta(seconds=seconds)
        runtime_setting.updated_by = operated_by
        runtime_setting.save(update_fields=["demo_time_enabled", "demo_now", "updated_by", "updated_at"])
        return runtime_setting

    @classmethod
    def jump_next_day_evening(cls, *, operated_by):
        if not cls.is_demo_allowed():
            raise RuntimeError("デモ時刻機能は無効です。")
        runtime_setting = cls.get_runtime_setting()
        base_local = cls.localtime(runtime_setting.demo_now or timezone.now())
        next_evening_local = (base_local + timedelta(days=1)).replace(hour=19, minute=0, second=0, microsecond=0)
        runtime_setting.demo_time_enabled = True
        runtime_setting.demo_now = next_evening_local.astimezone(timezone.get_current_timezone())
        runtime_setting.updated_by = operated_by
        runtime_setting.save(update_fields=["demo_time_enabled", "demo_now", "updated_by", "updated_at"])
        return runtime_setting

    @classmethod
    def reset_demo_time(cls, *, operated_by):
        if not cls.is_demo_allowed():
            raise RuntimeError("デモ時刻機能は無効です。")
        runtime_setting = cls.get_runtime_setting()
        runtime_setting.demo_time_enabled = False
        runtime_setting.demo_now = timezone.now()
        runtime_setting.updated_by = operated_by
        runtime_setting.save(update_fields=["demo_time_enabled", "demo_now", "updated_by", "updated_at"])
        return runtime_setting


class BusinessDateService:
    @classmethod
    def resolve(cls, dt: datetime | None = None):
        current = NowService.localtime(dt)
        closing_hour = settings.BUSINESS_DAY_CLOSING_HOUR
        if current.hour < closing_hour:
            return (current - timedelta(days=1)).date()
        return current.date()
