from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.services import NowService
from masters.models import EmployeeProfile

from .models import AttendanceRecord, EmployeeStatusLog
from .services import AttendanceStatusService


class AttendanceStatusServiceTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.user = user_model.objects.create_user(username="staff", password="pass")
        self.employee = EmployeeProfile.objects.create(
            employee_code="CAST900",
            employee_type=EmployeeProfile.EmployeeType.CAST,
            real_name="山田花子",
            display_name="ハナ",
            base_hourly_wage=3000,
        )

    def test_clock_in_creates_waiting_status(self):
        attendance = AttendanceStatusService.clock_in(employee=self.employee, operated_by=self.user)
        self.assertEqual(attendance.status, AttendanceRecord.Status.WORKING)
        active_log = EmployeeStatusLog.objects.get(attendance_record=attendance, ended_at__isnull=True)
        self.assertEqual(active_log.status, EmployeeStatusLog.Status.WAITING)

    def test_clock_out_closes_attendance(self):
        AttendanceStatusService.clock_in(employee=self.employee, operated_by=self.user)
        AttendanceStatusService.set_status(
            employee=self.employee,
            status=EmployeeStatusLog.Status.BREAK,
            operated_by=self.user,
        )
        attendance = AttendanceStatusService.clock_out(employee=self.employee, operated_by=self.user)
        self.assertEqual(attendance.status, AttendanceRecord.Status.FINISHED)
        self.assertIsNotNone(attendance.clock_out_at)


class AttendanceBoardViewTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.user = user_model.objects.create_user(username="floor", password="pass")
        self.employee = EmployeeProfile.objects.create(
            employee_code="BOY900",
            employee_type=EmployeeProfile.EmployeeType.BOY,
            real_name="黒服太郎",
            display_name="黒服 太郎",
            base_hourly_wage=1600,
        )
        AttendanceStatusService.clock_in(employee=self.employee, operated_by=self.user)
        self.client.force_login(self.user)

    def test_status_board_renders(self):
        response = self.client.get(reverse("attendance:status_board"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "出勤/待機管理")
        self.assertContains(response, self.employee.display_name)

    def test_apply_employee_action_updates_status(self):
        response = self.client.post(
            reverse("attendance:apply_employee_action", args=[self.employee.id]),
            {
                "action": "set_break",
                "next": reverse("attendance:status_board"),
            },
        )
        self.assertEqual(response.status_code, 302)
        active_log = EmployeeStatusLog.objects.filter(employee=self.employee, ended_at__isnull=True).first()
        self.assertIsNotNone(active_log)
        self.assertEqual(active_log.status, EmployeeStatusLog.Status.BREAK)
