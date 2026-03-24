from django.conf import settings
from django.db import models

from core.models import TimeStampedModel


class UserAIAssistantSetting(TimeStampedModel):
    class SpeechRecognitionEngine(models.TextChoices):
        BROWSER = "browser", "ブラウザ(Web Speech API)"

    class TtsModel(models.TextChoices):
        BROWSER = "browser", "ブラウザ標準"
        GPT_4O_MINI_TTS = "gpt-4o-mini-tts", "gpt-4o-mini-tts"

    class TtsVoice(models.TextChoices):
        ALLOY = "alloy", "alloy"
        ASH = "ash", "ash"
        CORAL = "coral", "coral"
        ECHO = "echo", "echo"
        FABLE = "fable", "fable"
        NOVA = "nova", "nova"
        ONYX = "onyx", "onyx"
        SAGE = "sage", "sage"
        SHIMMER = "shimmer", "shimmer"

    class LlmModel(models.TextChoices):
        GPT_5_MINI = "gpt-5-mini", "gpt-5-mini"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="ai_assistant_setting",
    )
    voice_input_enabled = models.BooleanField(default=True)
    speech_recognition_engine = models.CharField(
        max_length=30,
        choices=SpeechRecognitionEngine.choices,
        default=SpeechRecognitionEngine.BROWSER,
    )
    speech_synthesis_enabled = models.BooleanField(default=False)
    tts_model = models.CharField(max_length=50, choices=TtsModel.choices, default=TtsModel.GPT_4O_MINI_TTS)
    tts_voice = models.CharField(max_length=20, choices=TtsVoice.choices, default=TtsVoice.ALLOY)
    tts_style_prompt = models.CharField(max_length=200, blank=True)
    llm_model = models.CharField(max_length=50, choices=LlmModel.choices, default=LlmModel.GPT_5_MINI)
    personal_instruction = models.TextField(blank=True)
    debug_logging_enabled = models.BooleanField(default=False)
    skip_confirmation_enabled = models.BooleanField(default=False)

    class Meta:
        verbose_name = "AI個人設定"
        verbose_name_plural = "AI個人設定"

    def __str__(self):
        return f"AI設定({self.user})"
