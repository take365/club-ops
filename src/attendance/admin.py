from django.contrib import admin

from .models import AttendanceRecord, EmployeeStatusLog


@admin.register(AttendanceRecord)
class AttendanceRecordAdmin(admin.ModelAdmin):
    list_display = ("employee", "work_date", "clock_in_at", "clock_out_at", "worked_minutes", "status")
    list_filter = ("work_date", "status", "employee__employee_type")
    search_fields = ("employee__display_name", "employee__real_name")


@admin.register(EmployeeStatusLog)
class EmployeeStatusLogAdmin(admin.ModelAdmin):
    list_display = ("employee", "business_date", "status", "started_at", "ended_at", "related_sales_slip")
    list_filter = ("business_date", "status", "employee__employee_type")
    search_fields = ("employee__display_name", "employee__real_name", "note")
