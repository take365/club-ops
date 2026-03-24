from django.conf import settings

from core.services import BusinessDateService, NowService


def runtime_context(_request):
    current_time = NowService.localtime()
    demo_time_active = False
    if NowService.is_demo_allowed():
        demo_time_active = NowService.get_runtime_setting().demo_time_enabled
    return {
        "demo_time_allowed": NowService.is_demo_allowed(),
        "demo_current_time": current_time,
        "demo_business_date": BusinessDateService.resolve(current_time),
        "demo_time_active": demo_time_active,
        "demo_floor_refresh_interval_seconds": settings.DEMO_FLOOR_REFRESH_INTERVAL_SECONDS,
        "demo_auto_advance_seconds_per_refresh": settings.DEMO_AUTO_ADVANCE_SECONDS_PER_REFRESH,
    }
