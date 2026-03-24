import json
import time
from urllib import error as urllib_error
from urllib import request as urllib_request

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from core.exceptions import DomainError

from .forms import UserAIAssistantSettingForm
from .services import AIAccessService, AIExecutionService, AIInterpreterService, AISettingService, _write_debug_log


@login_required
def settings_view(request):
    if not AIAccessService.is_black_staff_target(request.user):
        messages.error(request, "このアカウントではAI設定を使えません。")
        return redirect("dashboard")
    setting = AISettingService.get_for_user(request.user)
    if request.method == "POST":
        form = UserAIAssistantSettingForm(request.POST, instance=setting)
        if form.is_valid():
            form.save()
            messages.success(request, "AI個人設定を更新しました。")
            return redirect("aiops:settings")
        messages.error(request, f"AI個人設定を確認してください。 {form.errors.as_text()}")
    else:
        form = UserAIAssistantSettingForm(instance=setting)
    return render(
        request,
        "aiops/settings.html",
        {
            "form": form,
            "setting": setting,
        },
    )


@login_required
@require_POST
def interpret(request):
    if not AIAccessService.assistant_available_for_path(user=request.user, path=request.POST.get("path", "")):
        return JsonResponse({"ok": False, "error": "この画面ではAI操作を使えません。"}, status=400)
    setting = AISettingService.get_for_user(request.user)
    if setting.debug_logging_enabled:
        _write_debug_log(
            "interpret_request",
            {
                "user_id": request.user.id,
                "username": request.user.username,
                "path": request.POST.get("path", ""),
                "scope": request.POST.get("scope", ""),
                "message": request.POST.get("message", ""),
                "history": request.POST.get("history", ""),
            },
        )
    try:
        raw_history = request.POST.get("history") or "[]"
        try:
            history = json.loads(raw_history)
        except json.JSONDecodeError:
            history = []
        action, debug = AIInterpreterService.interpret_with_debug(
            user=request.user,
            scope=request.POST.get("scope", ""),
            message=request.POST.get("message", ""),
            history=history,
        )
        if setting.debug_logging_enabled:
            _write_debug_log(
                "interpret_result",
                {
                    "user_id": request.user.id,
                    "username": request.user.username,
                    "action": action.as_dict(),
                    "debug": debug,
                },
            )
        return JsonResponse({"ok": True, "action": action.as_dict(), "debug": debug if setting.debug_logging_enabled else None})
    except DomainError as exc:
        if setting.debug_logging_enabled:
            _write_debug_log(
                "interpret_error",
                {
                    "user_id": request.user.id,
                    "username": request.user.username,
                    "error": str(exc),
                },
            )
        return JsonResponse({"ok": False, "error": str(exc)}, status=400)


@login_required
@require_POST
def execute(request):
    if not AIAccessService.assistant_available_for_path(user=request.user, path=request.POST.get("path", "")):
        return JsonResponse({"ok": False, "error": "この画面ではAI操作を使えません。"}, status=400)
    setting = AISettingService.get_for_user(request.user)
    started = time.perf_counter()
    raw_payload = request.POST.get("payload") or "{}"
    if setting.debug_logging_enabled:
        _write_debug_log(
            "execute_request",
            {
                "user_id": request.user.id,
                "username": request.user.username,
                "path": request.POST.get("path", ""),
                "action_type": request.POST.get("action_type", ""),
                "payload": raw_payload,
            },
        )
    try:
        payload = json.loads(raw_payload)
        result = AIExecutionService.execute(
            user=request.user,
            action_type=request.POST.get("action_type", ""),
            payload=payload,
        )
        debug = None
        if setting.debug_logging_enabled:
            debug = {"execute_ms": round((time.perf_counter() - started) * 1000, 1)}
            _write_debug_log(
                "execute_result",
                {
                    "user_id": request.user.id,
                    "username": request.user.username,
                    "result": result,
                    "debug": debug,
                },
            )
        return JsonResponse({"ok": True, **result, "debug": debug})
    except (DomainError, json.JSONDecodeError) as exc:
        if setting.debug_logging_enabled:
            _write_debug_log(
                "execute_error",
                {
                    "user_id": request.user.id,
                    "username": request.user.username,
                    "error": str(exc),
                },
            )
        return JsonResponse({"ok": False, "error": str(exc)}, status=400)
    except Exception as exc:  # noqa: BLE001
        if setting.debug_logging_enabled:
            _write_debug_log(
                "execute_error",
                {
                    "user_id": request.user.id,
                    "username": request.user.username,
                    "error": str(exc),
                },
            )
        return JsonResponse({"ok": False, "error": f"実行中にエラーが発生しました。 {exc}"}, status=500)


@login_required
@require_POST
def tts(request):
    if not AIAccessService.is_black_staff_target(request.user):
        return JsonResponse({"ok": False, "error": "このアカウントではAI読み上げを使えません。"}, status=403)
    setting = AISettingService.get_for_user(request.user)
    if not setting.speech_synthesis_enabled:
        return JsonResponse({"ok": False, "error": "読み上げが無効です。"}, status=400)
    text = (request.POST.get("text") or "").strip()
    if not text:
        return JsonResponse({"ok": False, "error": "読み上げる内容がありません。"}, status=400)
    if setting.tts_model == setting.TtsModel.BROWSER:
        return JsonResponse({"ok": False, "error": "ブラウザ標準読み上げを使用します。"}, status=400)
    if not settings.OPENAI_API_KEY:
        return JsonResponse({"ok": False, "error": "OpenAI APIキーが未設定です。"}, status=400)

    request_body = {
        "model": setting.tts_model,
        "voice": setting.tts_voice,
        "input": text,
        "response_format": "mp3",
    }
    if setting.tts_style_prompt:
        request_body["instructions"] = setting.tts_style_prompt
    req = urllib_request.Request(
        "https://api.openai.com/v1/audio/speech",
        data=json.dumps(request_body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {settings.OPENAI_API_KEY}",
        },
        method="POST",
    )
    try:
        with urllib_request.urlopen(req, timeout=30) as response:
            audio_bytes = response.read()
    except urllib_error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")
        return JsonResponse({"ok": False, "error": f"OpenAI TTS error: {detail}"}, status=502)
    except Exception as exc:  # noqa: BLE001
        return JsonResponse({"ok": False, "error": f"読み上げ音声の生成に失敗しました。 {exc}"}, status=502)
    return HttpResponse(audio_bytes, content_type="audio/mpeg")
