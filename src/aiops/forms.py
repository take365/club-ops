from django import forms

from .models import UserAIAssistantSetting


class UserAIAssistantSettingForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field_name in [
            "speech_recognition_engine",
            "tts_model",
            "tts_voice",
            "llm_model",
        ]:
            self.fields[field_name].required = False

    def clean_speech_recognition_engine(self):
        return self.cleaned_data.get("speech_recognition_engine") or UserAIAssistantSetting.SpeechRecognitionEngine.BROWSER

    def clean_tts_model(self):
        return self.cleaned_data.get("tts_model") or UserAIAssistantSetting.TtsModel.BROWSER

    def clean_tts_voice(self):
        return self.cleaned_data.get("tts_voice") or UserAIAssistantSetting.TtsVoice.ALLOY

    def clean_llm_model(self):
        return self.cleaned_data.get("llm_model") or UserAIAssistantSetting.LlmModel.GPT_5_MINI

    class Meta:
        model = UserAIAssistantSetting
        fields = [
            "voice_input_enabled",
            "speech_recognition_engine",
            "speech_synthesis_enabled",
            "tts_model",
            "tts_voice",
            "tts_style_prompt",
            "llm_model",
            "personal_instruction",
            "debug_logging_enabled",
            "skip_confirmation_enabled",
        ]
        labels = {
            "voice_input_enabled": "音声入力",
            "speech_recognition_engine": "音声認識",
            "speech_synthesis_enabled": "読み上げ",
            "tts_model": "読み上げモデル",
            "tts_voice": "話者",
            "tts_style_prompt": "読み上げ時の表現",
            "llm_model": "操作用LLM",
            "personal_instruction": "追加の個人要望",
            "debug_logging_enabled": "ログ出力",
            "skip_confirmation_enabled": "確認不要で即時実行",
        }
        widgets = {
            "tts_style_prompt": forms.TextInput(
                attrs={"placeholder": "短く業務的に、など"}
            ),
            "personal_instruction": forms.Textarea(
                attrs={
                    "rows": 5,
                    "placeholder": "訛りや言い回し、店内用語の違いなど",
                }
            ),
        }
