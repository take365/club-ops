from datetime import date, datetime
from decimal import Decimal

from django.forms.models import model_to_dict

from core.services import NowService

from .models import AuditLog


class AuditLogService:
    @staticmethod
    def _normalize(value):
        if isinstance(value, (datetime, date)):
            return value.isoformat()
        if isinstance(value, Decimal):
            return str(value)
        if isinstance(value, dict):
            return {key: AuditLogService._normalize(val) for key, val in value.items()}
        if isinstance(value, list):
            return [AuditLogService._normalize(item) for item in value]
        return value

    @staticmethod
    def serialize(instance):
        if instance is None:
            return None
        return AuditLogService._normalize(model_to_dict(instance))

    @classmethod
    def log(cls, *, event_type, target_table, target_id, business_date, before_data, after_data, reason, operated_by):
        return AuditLog.objects.create(
            event_type=event_type,
            target_table=target_table,
            target_id=target_id,
            business_date=business_date,
            before_data=before_data,
            after_data=after_data,
            reason=reason or "",
            operated_by=operated_by,
            operated_at=NowService.now(),
        )
