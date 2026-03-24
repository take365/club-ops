from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from attendance.models import EmployeeStatusLog
from attendance.services import AttendanceStatusService
from masters.models import EmployeeProfile, OptionPrice, Product, RatePlan, TableMaster
from sales.models import SalesSlip, SalesSlipItem, SeatingAssignment
from sales.forms import DiscountForm
from sales.services import CheckoutService, DiscountService, NominationService, SeatingService, SlipBuilderService


class SalesFlowTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="owner", password="pass")
        self.table = TableMaster.objects.create(table_code="A1", display_order=1)
        self.product = Product.objects.create(
            product_code="DR001",
            name="ハウスドリンク",
            product_category=Product.ProductCategory.DRINK,
            back_category=Product.BackCategory.FD_BACK,
            unit_price_ex_tax=1000,
            is_back_target=True,
            display_order=1,
        )
        RatePlan.objects.create(name="20:00 セット", start_time=timezone.datetime(2026, 3, 21, 20, 0).time(), amount_ex_tax=4000, duration_minutes=60)
        OptionPrice.objects.create(option_type=OptionPrice.OptionType.HONSHI, name="本指名", amount_ex_tax=1500)
        OptionPrice.objects.create(option_type=OptionPrice.OptionType.JONAI, name="場内指名", amount_ex_tax=500)
        OptionPrice.objects.create(option_type=OptionPrice.OptionType.DOUHAN, name="同伴", amount_ex_tax=4000)
        self.cast = EmployeeProfile.objects.create(
            employee_code="CAST001",
            employee_type=EmployeeProfile.EmployeeType.CAST,
            real_name="花子",
            display_name="ハナ",
            base_hourly_wage=3000,
        )

    def test_create_add_item_checkout(self):
        started_at = timezone.make_aware(timezone.datetime(2026, 3, 21, 20, 0))
        slip = SlipBuilderService.create_slip(
            table=self.table,
            guest_count=2,
            started_at=started_at,
            created_by=self.user,
        )
        SlipBuilderService.add_product_item(slip=slip, product=self.product, quantity=2)
        slip.refresh_from_db()
        self.assertEqual(slip.final_total_amount, 7200)
        CheckoutService.checkout(
            slip=slip,
            cash_amount=7200,
            card_amount=0,
            apply_customer_card_fee=False,
            operated_by=self.user,
        )
        slip.refresh_from_db()
        self.assertEqual(slip.status, SalesSlip.Status.CLOSED)

    def test_discount_form_requires_reason_category(self):
        form = DiscountForm(
            data={
                "discount_amount": 1000,
                "reason_category": "",
                "reason_text": "",
            }
        )
        self.assertFalse(form.is_valid())

    def test_discount_form_allows_empty_reason_text_for_non_other(self):
        form = DiscountForm(
            data={
                "discount_amount": 1000,
                "reason_category": "service",
                "reason_text": "",
            }
        )
        self.assertTrue(form.is_valid())

    def test_discount_form_allows_coupon(self):
        form = DiscountForm(
            data={
                "discount_amount": 1000,
                "reason_category": "coupon",
                "reason_text": "",
            }
        )
        self.assertTrue(form.is_valid())

    def test_discount_form_requires_reason_text_for_other(self):
        form = DiscountForm(
            data={
                "discount_amount": 1000,
                "reason_category": "other",
                "reason_text": "",
            }
        )
        self.assertFalse(form.is_valid())

    def test_can_assign_cast_and_add_honshi(self):
        started_at = timezone.make_aware(timezone.datetime(2026, 3, 21, 20, 0))
        slip = SlipBuilderService.create_slip(
            table=self.table,
            guest_count=2,
            started_at=started_at,
            created_by=self.user,
        )
        assignment = SeatingService.assign(
            slip=slip,
            employee=self.cast,
            assigned_at=started_at,
            created_by=self.user,
        )
        NominationService.add_item(
            slip=slip,
            item_type=SalesSlipItem.ItemType.HONSHI,
            employee=self.cast,
        )
        slip.refresh_from_db()
        assignment.refresh_from_db()
        self.assertIsNone(assignment.unassigned_at)
        self.assertTrue(slip.items.filter(item_type=SalesSlipItem.ItemType.HONSHI, employee=self.cast).exists())

    def test_apply_cast_actions_batch(self):
        second_cast = EmployeeProfile.objects.create(
            employee_code="CAST002",
            employee_type=EmployeeProfile.EmployeeType.CAST,
            real_name="美咲",
            display_name="ミサキ",
            base_hourly_wage=2800,
        )
        started_at = timezone.make_aware(timezone.datetime(2026, 3, 21, 20, 0))
        slip = SlipBuilderService.create_slip(
            table=self.table,
            guest_count=2,
            started_at=started_at,
            created_by=self.user,
        )
        assignment = SeatingService.assign(
            slip=slip,
            employee=self.cast,
            assigned_at=started_at,
            created_by=self.user,
        )
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("sales:apply_cast_actions", args=[slip.id]),
            {
                "in_employee_ids": [str(second_cast.id)],
                "honshi_employee_ids": [str(self.cast.id)],
                "out_assignment_ids": [str(assignment.id)],
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(slip.items.filter(item_type=SalesSlipItem.ItemType.HONSHI, employee=self.cast).exists())
        self.assertTrue(SeatingAssignment.objects.filter(sales_slip=slip, employee=second_cast, unassigned_at__isnull=True).exists())
        assignment.refresh_from_db()
        self.assertIsNotNone(assignment.unassigned_at)

    def test_slip_create_accepts_initial_casts_and_douhan(self):
        self.client.force_login(self.user)
        started_at = timezone.make_aware(timezone.datetime(2026, 3, 21, 20, 0)).strftime("%Y-%m-%dT%H:%M")
        response = self.client.post(
            reverse("sales:slip_create"),
            {
                "table": str(self.table.id),
                "guest_count": "2",
                "initial_set_count": "1",
                "started_at": started_at,
                "honshi_employee_ids": [str(self.cast.id)],
                "douhan_employee_ids": [str(self.cast.id)],
            },
        )
        self.assertEqual(response.status_code, 302)
        slip = SalesSlip.objects.latest("id")
        self.assertTrue(SeatingAssignment.objects.filter(sales_slip=slip, employee=self.cast, unassigned_at__isnull=True).exists())
        self.assertTrue(slip.items.filter(item_type=SalesSlipItem.ItemType.HONSHI, employee=self.cast).exists())
        self.assertTrue(slip.items.filter(item_type=SalesSlipItem.ItemType.DOUHAN).exists())

    def test_create_slip_with_two_sets_accumulates_rate_plans(self):
        RatePlan.objects.create(
            name="22:00 セット",
            start_time=timezone.datetime(2026, 3, 21, 22, 0).time(),
            amount_ex_tax=5000,
            duration_minutes=60,
        )
        started_at = timezone.make_aware(timezone.datetime(2026, 3, 21, 21, 0))
        slip = SlipBuilderService.create_slip(
            table=self.table,
            guest_count=2,
            started_at=started_at,
            created_by=self.user,
            initial_set_count=2,
        )
        set_items = list(slip.items.filter(item_type=SalesSlipItem.ItemType.SET).order_by("sort_order"))
        self.assertEqual(len(set_items), 2)
        self.assertEqual(set_items[0].unit_price_ex_tax, 4000)
        self.assertEqual(set_items[1].unit_price_ex_tax, 5000)

    def test_checkout_allows_discount_plus_customer_card_fee(self):
        started_at = timezone.make_aware(timezone.datetime(2026, 3, 21, 20, 0))
        slip = SlipBuilderService.create_slip(
            table=self.table,
            guest_count=2,
            started_at=started_at,
            created_by=self.user,
        )
        DiscountService.apply_breakdown(
            slip=slip,
            service_amount=1000,
            operated_by=self.user,
        )
        slip.refresh_from_db()
        discounted_total = slip.final_total_amount
        fee_amount = round(discounted_total * 0.10)
        CheckoutService.checkout(
            slip=slip,
            cash_amount=0,
            card_amount=discounted_total + fee_amount,
            apply_customer_card_fee=True,
            operated_by=self.user,
        )
        slip.refresh_from_db()
        self.assertEqual(slip.card_fee_amount, fee_amount)
        self.assertEqual(slip.final_total_amount, discounted_total + fee_amount)
        self.assertEqual(slip.status, SalesSlip.Status.CLOSED)

    def test_checkout_unassigns_casts_and_returns_to_waiting(self):
        started_at = timezone.make_aware(timezone.datetime(2026, 3, 21, 20, 0))
        AttendanceStatusService.clock_in(employee=self.cast, operated_by=self.user)
        slip = SlipBuilderService.create_slip(
            table=self.table,
            guest_count=2,
            started_at=started_at,
            created_by=self.user,
        )
        assignment = SeatingService.assign(
            slip=slip,
            employee=self.cast,
            assigned_at=started_at,
            created_by=self.user,
        )
        CheckoutService.checkout(
            slip=slip,
            cash_amount=slip.final_total_amount,
            card_amount=0,
            apply_customer_card_fee=False,
            operated_by=self.user,
        )
        assignment.refresh_from_db()
        self.assertIsNotNone(assignment.unassigned_at)
        active_log = EmployeeStatusLog.objects.filter(employee=self.cast, ended_at__isnull=True).order_by("-started_at").first()
        self.assertIsNotNone(active_log)
        self.assertEqual(active_log.status, EmployeeStatusLog.Status.WAITING)

    def test_unassign_ignores_closed_slip_assignments_for_waiting_transition(self):
        started_at = timezone.make_aware(timezone.datetime(2026, 3, 21, 20, 0))
        AttendanceStatusService.clock_in(employee=self.cast, operated_by=self.user)
        old_slip = SlipBuilderService.create_slip(
            table=self.table,
            guest_count=2,
            started_at=started_at,
            created_by=self.user,
        )
        old_assignment = SeatingService.assign(
            slip=old_slip,
            employee=self.cast,
            assigned_at=started_at,
            created_by=self.user,
        )
        old_slip.status = SalesSlip.Status.CLOSED
        old_slip.save(update_fields=["status", "updated_at"])

        new_table = TableMaster.objects.create(table_code="A2", display_order=2)
        new_slip = SlipBuilderService.create_slip(
            table=new_table,
            guest_count=2,
            started_at=started_at,
            created_by=self.user,
        )
        new_assignment = SeatingService.assign(
            slip=new_slip,
            employee=self.cast,
            assigned_at=started_at,
            created_by=self.user,
        )
        SeatingService.unassign(
            assignment=new_assignment,
            operated_at=timezone.make_aware(timezone.datetime(2026, 3, 21, 20, 30)),
            operated_by=self.user,
        )
        old_assignment.refresh_from_db()
        active_log = EmployeeStatusLog.objects.filter(employee=self.cast, ended_at__isnull=True).order_by("-started_at").first()
        self.assertIsNotNone(active_log)
        self.assertEqual(active_log.status, EmployeeStatusLog.Status.WAITING)

    def test_rounding_suggestion_examples(self):
        self.assertEqual(DiscountService.suggest_rounding_amount(36880), 1880)
        self.assertEqual(DiscountService.suggest_rounding_amount(12340), 340)
        self.assertEqual(DiscountService.suggest_rounding_amount(58760), 3760)
        self.assertEqual(DiscountService.suggest_rounding_amount(9850), 850)
        self.assertEqual(DiscountService.suggest_rounding_amount(103400), 3400)
