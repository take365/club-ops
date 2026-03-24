from django.db import transaction

from core.exceptions import ValidationError
from core.services import BusinessDateService, NowService

from .models import AttendanceRecord, EmployeeStatusLog


class AttendanceStatusService:
    @classmethod
    def get_open_attendance(cls, *, employee, business_date=None):
        business_date = business_date or BusinessDateService.resolve()
        return (
            AttendanceRecord.objects.filter(
                employee=employee,
                work_date=business_date,
                status=AttendanceRecord.Status.WORKING,
            )
            .order_by("-clock_in_at", "-id")
            .first()
        )

    @classmethod
    def get_active_status_log(cls, *, employee, business_date=None):
        business_date = business_date or BusinessDateService.resolve()
        return (
            EmployeeStatusLog.objects.filter(
                employee=employee,
                business_date=business_date,
                ended_at__isnull=True,
            )
            .order_by("-started_at", "-id")
            .first()
        )

    @classmethod
    @transaction.atomic
    def clock_in(cls, *, employee, operated_by, note=""):
        business_date = BusinessDateService.resolve()
        attendance = cls.get_open_attendance(employee=employee, business_date=business_date)
        current_time = NowService.now()
        if attendance is None:
            attendance = AttendanceRecord.objects.create(
                employee=employee,
                work_date=business_date,
                clock_in_at=current_time,
                break_minutes=0,
                worked_minutes=0,
                status=AttendanceRecord.Status.WORKING,
                created_by=operated_by,
                updated_by=operated_by,
            )
        active_log = cls.get_active_status_log(employee=employee, business_date=business_date)
        if active_log is None:
            EmployeeStatusLog.objects.create(
                employee=employee,
                attendance_record=attendance,
                business_date=business_date,
                status=EmployeeStatusLog.Status.WAITING,
                started_at=current_time,
                changed_by=operated_by,
                note=note,
            )
        return attendance

    @classmethod
    @transaction.atomic
    def set_status(cls, *, employee, status, operated_by, related_sales_slip=None, note=""):
        if status not in EmployeeStatusLog.Status.values:
            raise ValidationError("変更できない状態です。")
        business_date = BusinessDateService.resolve()
        attendance = cls.get_open_attendance(employee=employee, business_date=business_date)
        if attendance is None:
            raise ValidationError("出勤中の勤怠がありません。先に出勤登録してください。")
        current_time = NowService.now()
        active_log = cls.get_active_status_log(employee=employee, business_date=business_date)
        if active_log and active_log.status == status and active_log.related_sales_slip_id == getattr(related_sales_slip, "id", None):
            return active_log
        if active_log:
            active_log.ended_at = current_time
            active_log.save(update_fields=["ended_at", "updated_at"])
        return EmployeeStatusLog.objects.create(
            employee=employee,
            attendance_record=attendance,
            business_date=business_date,
            status=status,
            started_at=current_time,
            related_sales_slip=related_sales_slip,
            changed_by=operated_by,
            note=note,
        )

    @classmethod
    @transaction.atomic
    def clock_out(cls, *, employee, operated_by, note=""):
        business_date = BusinessDateService.resolve()
        attendance = cls.get_open_attendance(employee=employee, business_date=business_date)
        if attendance is None:
            raise ValidationError("出勤中の勤怠がありません。")
        current_time = NowService.now()
        active_log = cls.get_active_status_log(employee=employee, business_date=business_date)
        if active_log:
            active_log.ended_at = current_time
            if note and not active_log.note:
                active_log.note = note
                active_log.save(update_fields=["ended_at", "note", "updated_at"])
            else:
                active_log.save(update_fields=["ended_at", "updated_at"])
        total_minutes = max(int((current_time - attendance.clock_in_at).total_seconds() // 60), 0)
        break_total_minutes = 0
        for break_log in attendance.status_logs.filter(status=EmployeeStatusLog.Status.BREAK):
            ended_at = break_log.ended_at or current_time
            break_total_minutes += max(int((ended_at - break_log.started_at).total_seconds() // 60), 0)
        attendance.clock_out_at = current_time
        attendance.break_minutes = break_total_minutes
        attendance.worked_minutes = max(total_minutes - break_total_minutes, 0)
        attendance.status = AttendanceRecord.Status.FINISHED
        attendance.updated_by = operated_by
        attendance.save(
            update_fields=[
                "clock_out_at",
                "break_minutes",
                "worked_minutes",
                "status",
                "updated_by",
                "updated_at",
            ]
        )
        return attendance
