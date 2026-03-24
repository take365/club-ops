from django.conf import settings
from django.db import models


class AuditLog(models.Model):
    event_type = models.CharField(max_length=50)
    target_table = models.CharField(max_length=50)
    target_id = models.BigIntegerField()
    business_date = models.DateField(null=True, blank=True)
    before_data = models.JSONField(null=True, blank=True)
    after_data = models.JSONField(null=True, blank=True)
    reason = models.CharField(max_length=255, blank=True)
    operated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="audit_logs")
    operated_at = models.DateTimeField()

    class Meta:
        ordering = ["-operated_at", "-id"]

