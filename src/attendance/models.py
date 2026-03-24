from django.conf import settings
from django.db import models

from core.models import TimeStampedModel


class AttendanceRecord(TimeStampedModel):
    class Status(models.TextChoices):
        WORKING = "working", "勤務中"
        FINISHED = "finished", "勤務終了"

    employee = models.ForeignKey("masters.EmployeeProfile", on_delete=models.PROTECT, related_name="attendance_records")
    work_date = models.DateField()
    clock_in_at = models.DateTimeField()
    clock_out_at = models.DateTimeField(null=True, blank=True)
    break_minutes = models.PositiveIntegerField(default=0)
    worked_minutes = models.PositiveIntegerField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.WORKING)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_attendance_records")
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="updated_attendance_records")

    class Meta:
        ordering = ["-work_date", "employee__display_name"]

    def __str__(self):
        return f"{self.employee} {self.work_date}"


class EmployeeStatusLog(TimeStampedModel):
    class Status(models.TextChoices):
        WAITING = "waiting", "待機"
        SERVING = "serving", "接客中"
        BREAK = "break", "休憩"

    employee = models.ForeignKey("masters.EmployeeProfile", on_delete=models.PROTECT, related_name="status_logs")
    attendance_record = models.ForeignKey(AttendanceRecord, on_delete=models.CASCADE, related_name="status_logs")
    business_date = models.DateField()
    status = models.CharField(max_length=20, choices=Status.choices)
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    related_sales_slip = models.ForeignKey(
        "sales.SalesSlip",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="employee_status_logs",
    )
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="employee_status_logs")
    note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-started_at", "-id"]

    def __str__(self):
        return f"{self.employee} {self.get_status_display()} {self.started_at}"
