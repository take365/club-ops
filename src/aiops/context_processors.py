from .services import AIAccessService, AISettingService


def assistant_context(request):
    if not request.user.is_authenticated:
        return {
            "ai_assistant_available": False,
            "ai_assistant_nav_available": False,
            "ai_assistant_setting": None,
            "ai_assistant_scope": "",
        }
    nav_available = AIAccessService.is_black_staff_target(request.user)
    available = AIAccessService.assistant_available_for_path(user=request.user, path=request.path)
    setting = AISettingService.get_for_user(request.user)
    scope = "floor" if request.path.startswith("/sales/floor/") else ""
    return {
        "ai_assistant_available": available,
        "ai_assistant_nav_available": nav_available,
        "ai_assistant_setting": setting,
        "ai_assistant_scope": scope,
    }
