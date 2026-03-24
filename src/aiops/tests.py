from datetime import datetime
import json
from zoneinfo import ZoneInfo

from django.contrib.auth.models import Group, User
from django.test import Client, TestCase

from attendance.models import AttendanceRecord, EmployeeStatusLog
from cashbook.models import CashCollection
from core.services import BusinessDateService
from masters.models import EmployeeProfile, Product, RatePlan, TableMaster
from sales.services import SlipBuilderService


class AIOperationTests(TestCase):
    def setUp(self):
        for name in ["owner", "floor_staff", "cast"]:
            Group.objects.get_or_create(name=name)
        self.user = User.objects.create_user(username="floor", password="floorpass", is_staff=True)
        self.user.groups.add(Group.objects.get(name="floor_staff"))
        self.client = Client()
        self.client.login(username="floor", password="floorpass")
        self.table = TableMaster.objects.create(table_code="A1", display_order=1)
        self.product = Product.objects.create(
            product_code="P001",
            name="モエ",
            product_category=Product.ProductCategory.BOTTLE,
            unit_price_ex_tax=10000,
            display_order=1,
        )
        self.cast = EmployeeProfile.objects.create(
            employee_code="CAST001",
            employee_type=EmployeeProfile.EmployeeType.CAST,
            real_name="花子",
            display_name="ハナ",
            display_order=1,
            base_hourly_wage=3000,
        )
        RatePlan.objects.create(
            name="20時セット",
            start_time="20:00",
            amount_ex_tax=5000,
            duration_minutes=60,
        )

    def test_floor_ai_can_interpret_and_execute_product_add(self):
        started_at = datetime(2026, 3, 24, 20, 0, tzinfo=ZoneInfo("Asia/Tokyo"))
        slip = SlipBuilderService.create_slip(
            table=self.table,
            guest_count=2,
            started_at=started_at,
            created_by=self.user,
        )
        response = self.client.post(
            "/ai/interpret/",
            {
                "scope": "floor",
                "path": "/sales/floor/",
                "message": "A1にモエ1本",
            },
        )
        self.assertEqual(response.status_code, 200)
        action = response.json()["action"]
        self.assertEqual(action["action_type"], "add_product_item")

        execute = self.client.post(
            "/ai/execute/",
            {
                "path": "/sales/floor/",
                "action_type": action["action_type"],
                "payload": json.dumps(action["payload"]),
            },
        )
        self.assertEqual(execute.status_code, 200)
        slip.refresh_from_db()
        self.assertEqual(slip.items.filter(item_type="drink", item_name="モエ").count(), 1)

    def test_floor_ai_can_execute_cast_assignment(self):
        started_at = datetime(2026, 3, 24, 20, 0, tzinfo=ZoneInfo("Asia/Tokyo"))
        slip = SlipBuilderService.create_slip(
            table=self.table,
            guest_count=2,
            started_at=started_at,
            created_by=self.user,
        )
        attendance = AttendanceRecord.objects.create(
            employee=self.cast,
            work_date=BusinessDateService.resolve(started_at),
            clock_in_at=started_at,
            break_minutes=0,
            worked_minutes=0,
            status=AttendanceRecord.Status.WORKING,
            created_by=self.user,
            updated_by=self.user,
        )
        EmployeeStatusLog.objects.create(
            employee=self.cast,
            attendance_record=attendance,
            business_date=BusinessDateService.resolve(started_at),
            status=EmployeeStatusLog.Status.WAITING,
            started_at=started_at,
            changed_by=self.user,
        )
        execute = self.client.post(
            "/ai/execute/",
            {
                "path": "/sales/floor/",
                "action_type": "add_seating_assignment",
                "payload": json.dumps({"table_id": self.table.id, "employee_id": self.cast.id}),
            },
        )
        self.assertEqual(execute.status_code, 200)
        self.assertEqual(slip.seating_assignments.filter(employee=self.cast, unassigned_at__isnull=True).count(), 1)

    def test_cashbook_ai_endpoint_is_blocked(self):
        response = self.client.post(
            "/ai/interpret/",
            {
                "scope": "cashbook",
                "path": "/cashbook/",
                "message": "途中回収 1万円 金庫投入",
            },
        )
        self.assertEqual(response.status_code, 400)
