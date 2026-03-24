from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand

from cashbook.services import DailyPayoutService
from attendance.models import AttendanceRecord, EmployeeStatusLog
from masters.management.commands.seed_initial_data import Command as SeedInitialDataCommand
from masters.models import CastProfile, EmployeeProfile, Product, TableMaster
from sales.models import SeatingAssignment
from sales.services import CheckoutService, DiscountService, ExtensionService, SlipBuilderService


class Command(BaseCommand):
    help = "Create demo users and sample business data for manual testing."

    def handle(self, *args, **options):
        User = get_user_model()

        SeedInitialDataCommand().handle()

        owner, _ = User.objects.get_or_create(username="owner")
        owner.set_password("ownerpass")
        owner.is_staff = True
        owner.is_superuser = True
        owner.save()

        floor_staff, _ = User.objects.get_or_create(username="floor")
        floor_staff.set_password("floorpass")
        floor_staff.is_staff = True
        floor_staff.save()

        groups = {group.name: group for group in Group.objects.filter(name__in=["owner", "floor_staff", "cast"])}
        owner.groups.add(groups["owner"])
        floor_staff.groups.add(groups["floor_staff"])

        cast_specs = [
            ("cast1", "castpass", "CAST001", "花子", "ハナ", 3000, 50),
            ("cast2", "castpass", "CAST002", "美咲", "ミサキ", 2800, 45),
            ("cast3", "castpass", "CAST003", "莉子", "リコ", 2800, 40),
            ("cast4", "castpass", "CAST004", "あや", "アヤ", 3000, 55),
            ("cast5", "castpass", "CAST005", "ゆい", "ユイ", 2600, 35),
            ("cast6", "castpass", "CAST006", "さき", "サキ", 2600, 35),
        ]
        cast_employees = []
        for username, password, code, real_name, display_name, wage, guarantee in cast_specs:
            cast_user, _ = User.objects.get_or_create(username=username)
            cast_user.set_password(password)
            cast_user.save()
            cast_user.groups.add(groups["cast"])
            cast_employee, _ = EmployeeProfile.objects.get_or_create(
                employee_code=code,
            )
            cast_employee.employee_type = EmployeeProfile.EmployeeType.CAST
            cast_employee.real_name = real_name
            cast_employee.display_name = display_name
            cast_employee.base_hourly_wage = wage
            cast_employee.user = cast_user
            cast_employee.save()
            if not hasattr(cast_employee, "cast_profile"):
                CastProfile.objects.create(
                    employee=cast_employee,
                    sales_guarantee_rate=guarantee,
                    back_fee_food_drink=150,
                    back_fee_honshi=300,
                    back_fee_douhan=4000,
                )
            else:
                cast_profile = cast_employee.cast_profile
                cast_profile.sales_guarantee_rate = guarantee
                cast_profile.back_fee_food_drink = 150
                cast_profile.back_fee_honshi = 300
                cast_profile.back_fee_douhan = 4000
                cast_profile.save()
            cast_employees.append(cast_employee)

        boy_employee, _ = EmployeeProfile.objects.get_or_create(
            employee_code="BOY001",
            defaults={
                "employee_type": EmployeeProfile.EmployeeType.BOY,
                "real_name": "太郎",
                "display_name": "黒服 太郎",
                "base_hourly_wage": 1500,
                "user": floor_staff,
            },
        )

        started_at = datetime.now(ZoneInfo("Asia/Tokyo")).replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
        business_date = started_at.date()
        tables = list(TableMaster.objects.order_by("display_order")[:2])
        table = tables[0] if tables else None
        product = Product.objects.filter(is_back_target=True).order_by("display_order").first()

        for cleanup_table in tables:
            existing_open_slips = list(
                cleanup_table.sales_slips.filter(status="open", business_date=business_date).order_by("-id")
            )
            for duplicate_slip in existing_open_slips[1:]:
                duplicate_slip.status = "cancelled"
                duplicate_slip.save(update_fields=["status", "updated_at"])

        if table and product:
            slip = (
                table.sales_slips.filter(status="open", business_date=business_date).order_by("-id").first()
                or SlipBuilderService.create_slip(
                    table=table,
                    guest_count=2,
                    started_at=started_at,
                    created_by=floor_staff,
                )
            )
            if not slip.seating_assignments.exists():
                SeatingAssignment.objects.create(
                    sales_slip=slip,
                    employee=cast_employees[0],
                    assigned_at=started_at,
                    created_by=floor_staff,
                )
                SeatingAssignment.objects.create(
                    sales_slip=slip,
                    employee=cast_employees[1],
                    assigned_at=started_at + timedelta(minutes=5),
                    created_by=floor_staff,
                )
            if slip.items.filter(item_type="drink").count() == 0:
                SlipBuilderService.add_product_item(slip=slip, product=product, quantity=2, employee=cast_employees[0])
            if slip.extension_minutes == 0:
                ExtensionService.extend(slip=slip, extension_minutes=30, operated_by=floor_staff)

        if len(tables) > 1 and product:
            second_table = tables[1]
            second_slip = (
                second_table.sales_slips.filter(status="open", business_date=business_date).order_by("-id").first()
                or SlipBuilderService.create_slip(
                    table=second_table,
                    guest_count=3,
                    started_at=started_at + timedelta(minutes=10),
                    created_by=floor_staff,
                )
            )
            if not second_slip.seating_assignments.exists():
                SeatingAssignment.objects.create(
                    sales_slip=second_slip,
                    employee=cast_employees[2],
                    assigned_at=started_at + timedelta(minutes=10),
                    created_by=floor_staff,
                )
                SeatingAssignment.objects.create(
                    sales_slip=second_slip,
                    employee=cast_employees[3],
                    assigned_at=started_at + timedelta(minutes=20),
                    created_by=floor_staff,
                )
            if second_slip.items.filter(item_type="drink").count() == 0:
                SlipBuilderService.add_product_item(slip=second_slip, product=product, quantity=3, employee=cast_employees[2])

        working_casts = cast_employees[:4]
        for index, cast_employee in enumerate(working_casts):
            attendance, _ = AttendanceRecord.objects.get_or_create(
                employee=cast_employee,
                work_date=business_date,
                defaults={
                    "clock_in_at": started_at - timedelta(minutes=index * 10),
                    "clock_out_at": None,
                    "break_minutes": 0,
                    "worked_minutes": 60 + index * 10,
                    "status": AttendanceRecord.Status.WORKING,
                    "created_by": floor_staff,
                    "updated_by": floor_staff,
                },
            )
            active_slip = (
                cast_employee.seating_assignments.filter(unassigned_at__isnull=True)
                .select_related("sales_slip")
                .order_by("-assigned_at", "-id")
                .first()
            )
            if not attendance.status_logs.filter(ended_at__isnull=True).exists():
                EmployeeStatusLog.objects.create(
                    employee=cast_employee,
                    attendance_record=attendance,
                    business_date=business_date,
                    status=EmployeeStatusLog.Status.SERVING if active_slip else EmployeeStatusLog.Status.WAITING,
                    started_at=attendance.clock_in_at,
                    related_sales_slip=active_slip.sales_slip if active_slip else None,
                    changed_by=floor_staff,
                )

        boy_attendance, _ = AttendanceRecord.objects.get_or_create(
            employee=boy_employee,
            work_date=business_date,
            defaults={
                "clock_in_at": started_at - timedelta(minutes=20),
                "clock_out_at": None,
                "break_minutes": 0,
                "worked_minutes": 80,
                "status": AttendanceRecord.Status.WORKING,
                "created_by": floor_staff,
                "updated_by": floor_staff,
            },
        )
        if not boy_attendance.status_logs.filter(ended_at__isnull=True).exists():
            EmployeeStatusLog.objects.create(
                employee=boy_employee,
                attendance_record=boy_attendance,
                business_date=business_date,
                status=EmployeeStatusLog.Status.WAITING,
                started_at=boy_attendance.clock_in_at,
                changed_by=floor_staff,
            )

        payout_exists = cast_employees[0].daily_payouts.exists()
        if not payout_exists:
            DailyPayoutService.create_payout(
                employee=cast_employees[0],
                payout_date=started_at.date(),
                requested_amount=10000,
                payment_method="cash",
                created_by=owner,
            )

        self.stdout.write(self.style.SUCCESS("Demo data seeded."))
        self.stdout.write("owner / ownerpass")
        self.stdout.write("floor / floorpass")
        self.stdout.write("cast1 / castpass")
