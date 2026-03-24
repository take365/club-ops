from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.exceptions import DomainError
from core.services import BusinessDateService, NowService
from masters.models import EmployeeProfile
from sales.models import SeatingAssignment

from .models import AttendanceRecord, EmployeeStatusLog
from .services import AttendanceStatusService


STATUS_ORDER = {
    "working_serving": 0,
    "working_waiting": 1,
    "working_break": 2,
    "working_unknown": 3,
    "off": 4,
}


def _minutes_label(total_minutes):
    total_minutes = max(int(total_minutes or 0), 0)
    hours, minutes = divmod(total_minutes, 60)
    if hours and minutes:
        return f"{hours}時間{minutes}分"
    if hours:
        return f"{hours}時間"
    return f"{minutes}分"


def _break_minutes(attendance, current_time):
    if not attendance:
        return 0
    total = 0
    for break_log in attendance.status_logs.filter(status=EmployeeStatusLog.Status.BREAK).order_by("started_at", "id"):
        ended_at = break_log.ended_at or current_time
        total += max(int((ended_at - break_log.started_at).total_seconds() // 60), 0)
    return total


def _status_meta(attendance, status_log):
    if not attendance:
        return {
            "code": "off",
            "label": "未出勤",
            "chip_class": "status-closed",
            "sort_key": STATUS_ORDER["off"],
        }
    if not status_log:
        return {
            "code": "working_unknown",
            "label": "勤務中",
            "chip_class": "status-open",
            "sort_key": STATUS_ORDER["working_unknown"],
        }
    if attendance.employee.employee_type == EmployeeProfile.EmployeeType.BOY and status_log.status != EmployeeStatusLog.Status.BREAK:
        return {
            "code": "working_staff",
            "label": "勤務中",
            "chip_class": "status-alert",
            "sort_key": STATUS_ORDER["working_waiting"],
        }
    mapping = {
        EmployeeStatusLog.Status.WAITING: ("waiting", "待機", "status-open", STATUS_ORDER["working_waiting"]),
        EmployeeStatusLog.Status.SERVING: ("serving", "接客中", "status-alert", STATUS_ORDER["working_serving"]),
        EmployeeStatusLog.Status.BREAK: ("break", "休憩", "status-closed", STATUS_ORDER["working_break"]),
    }
    code, label, chip_class, sort_key = mapping.get(
        status_log.status,
        ("working_unknown", "勤務中", "status-open", STATUS_ORDER["working_unknown"]),
    )
    return {
        "code": code,
        "label": label,
        "chip_class": chip_class,
        "sort_key": sort_key,
    }


@login_required
def status_board(request):
    business_date = BusinessDateService.resolve()
    employee_type_filter = request.GET.get("employee_type", "all")
    status_filter = request.GET.get("status", "all")
    sort_key = request.GET.get("sort", "default")

    employees = list(EmployeeProfile.objects.filter(is_active=True).order_by("employee_type", "display_order", "employee_code", "display_name"))

    attendance_records = {}
    for record in (
        AttendanceRecord.objects.filter(
            work_date=business_date,
            status=AttendanceRecord.Status.WORKING,
        )
        .select_related("employee")
        .order_by("-clock_in_at", "-id")
    ):
        attendance_records.setdefault(record.employee_id, record)
    active_status_logs = {}
    for log in (
        EmployeeStatusLog.objects.filter(business_date=business_date, ended_at__isnull=True)
        .select_related("employee", "attendance_record", "related_sales_slip__table")
        .order_by("-started_at", "-id")
    ):
        active_status_logs.setdefault(log.employee_id, log)
    active_assignments = {}
    for assignment in (
        SeatingAssignment.objects.filter(unassigned_at__isnull=True, sales_slip__status="open")
        .select_related("employee", "sales_slip__table")
        .order_by("-assigned_at", "-id")
    ):
        active_assignments.setdefault(assignment.employee_id, assignment)

    all_rows = []
    rows = []
    current_time = NowService.now()
    for employee in employees:
        attendance = attendance_records.get(employee.id)
        status_log = active_status_logs.get(employee.id)
        assignment = active_assignments.get(employee.id)
        status_meta = _status_meta(attendance, status_log)
        status_started_at = status_log.started_at if status_log else (attendance.clock_in_at if attendance else None)
        status_duration_label = _minutes_label((current_time - status_started_at).total_seconds() // 60) if status_started_at else "-"
        work_duration_label = _minutes_label((current_time - attendance.clock_in_at).total_seconds() // 60) if attendance else "-"
        break_minutes = _break_minutes(attendance, current_time) if attendance else 0
        break_duration_label = _minutes_label(break_minutes) if attendance else "-"
        waiting_sort_minutes = 0
        if row_status_code := status_meta["code"]:
            if row_status_code == "waiting":
                waiting_sort_minutes = max(int((current_time - status_started_at).total_seconds() // 60), 0) if status_started_at else 0
        row = {
            "employee": employee,
            "attendance": attendance,
            "status_log": status_log,
            "status": status_meta,
            "clock_in_at": NowService.localtime(attendance.clock_in_at) if attendance else None,
            "status_duration_label": status_duration_label,
            "work_duration_label": work_duration_label,
            "break_duration_label": break_duration_label,
            "break_minutes": break_minutes,
            "waiting_sort_minutes": waiting_sort_minutes,
            "current_table": assignment.sales_slip.table if assignment else None,
            "current_slip": assignment.sales_slip if assignment else None,
        }
        all_rows.append(row)
        if employee_type_filter != "all" and employee.employee_type != employee_type_filter:
            continue
        if status_filter != "all" and row["status"]["code"] != status_filter:
            continue
        rows.append(row)

    if sort_key == "name":
        all_rows.sort(key=lambda row: (row["employee"].employee_type, row["employee"].display_name, row["employee"].employee_code))
        rows.sort(key=lambda row: (row["employee"].employee_type, row["employee"].display_name, row["employee"].employee_code))
    elif sort_key == "waiting":
        all_rows.sort(
            key=lambda row: (
                -row["waiting_sort_minutes"],
                row["employee"].employee_type,
                row["employee"].display_order,
                row["employee"].employee_code,
            )
        )
        rows.sort(
            key=lambda row: (
                -row["waiting_sort_minutes"],
                row["employee"].employee_type,
                row["employee"].display_order,
                row["employee"].employee_code,
            )
        )
    else:
        all_rows.sort(
            key=lambda row: (
                row["employee"].employee_type,
                row["employee"].display_order,
                row["employee"].employee_code,
                row["employee"].display_name,
            )
        )
        rows.sort(
            key=lambda row: (
                row["employee"].employee_type,
                row["employee"].display_order,
                row["employee"].employee_code,
                row["employee"].display_name,
            )
        )

    context = {
        "business_date": business_date,
        "current_time": NowService.localtime(),
        "rows": rows,
        "employee_type_filter": employee_type_filter,
        "status_filter": status_filter,
        "sort_key": sort_key,
        "summary": {
            "working_count": len([row for row in all_rows if row["attendance"]]),
            "cast_waiting_count": len(
                [
                    row
                    for row in all_rows
                    if row["employee"].employee_type == EmployeeProfile.EmployeeType.CAST and row["status"]["code"] == "waiting"
                ]
            ),
            "cast_serving_count": len(
                [
                    row
                    for row in all_rows
                    if row["employee"].employee_type == EmployeeProfile.EmployeeType.CAST and row["status"]["code"] == "serving"
                ]
            ),
            "cast_break_count": len(
                [
                    row
                    for row in all_rows
                    if row["employee"].employee_type == EmployeeProfile.EmployeeType.CAST and row["status"]["code"] == "break"
                ]
            ),
            "boy_working_count": len(
                [
                    row
                    for row in all_rows
                    if row["employee"].employee_type == EmployeeProfile.EmployeeType.BOY and row["attendance"] and row["status"]["code"] != "break"
                ]
            ),
            "boy_break_count": len(
                [
                    row
                    for row in all_rows
                    if row["employee"].employee_type == EmployeeProfile.EmployeeType.BOY and row["status"]["code"] == "break"
                ]
            ),
        },
    }
    return render(request, "attendance/status_board.html", context)


@login_required
@require_POST
def apply_employee_action(request, employee_id):
    employee = get_object_or_404(EmployeeProfile, pk=employee_id, is_active=True)
    action = request.POST.get("action")
    next_url = request.POST.get("next") or "attendance:status_board"
    try:
        if action == "clock_in":
            AttendanceStatusService.clock_in(employee=employee, operated_by=request.user)
            messages.success(request, f"{employee.display_name} を出勤にしました。")
        elif action == "set_break":
            active_log = AttendanceStatusService.get_active_status_log(employee=employee)
            if active_log and active_log.status == EmployeeStatusLog.Status.BREAK:
                AttendanceStatusService.set_status(
                    employee=employee,
                    status=EmployeeStatusLog.Status.WAITING,
                    operated_by=request.user,
                )
                messages.success(request, f"{employee.display_name} を勤務に戻しました。")
            else:
                AttendanceStatusService.set_status(
                    employee=employee,
                    status=EmployeeStatusLog.Status.BREAK,
                    operated_by=request.user,
                )
                messages.success(request, f"{employee.display_name} を休憩にしました。")
        elif action == "clock_out":
            AttendanceStatusService.clock_out(employee=employee, operated_by=request.user)
            messages.success(request, f"{employee.display_name} を退勤にしました。")
        else:
            messages.error(request, "実行できない操作です。")
    except DomainError as exc:
        messages.error(request, str(exc))
    return redirect(next_url)
