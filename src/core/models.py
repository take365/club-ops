from django.db import models


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class ActiveFlagModel(models.Model):
    is_active = models.BooleanField(default=True)

    class Meta:
        abstract = True


class RuntimeSetting(TimeStampedModel):
    demo_time_enabled = models.BooleanField(default=False)
    demo_now = models.DateTimeField(null=True, blank=True)
    updated_by = models.ForeignKey(
        "auth.User",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="updated_runtime_settings",
    )

    class Meta:
        verbose_name = "実行時設定"
        verbose_name_plural = "実行時設定"

    def __str__(self):
        return "Runtime Setting"
