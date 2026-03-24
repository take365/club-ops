from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase

from cashbook.models import CashCollection, CashPreparation
from cashbook.services import CashPreparationService, DailyPayoutService
from masters.models import EmployeeProfile


class DailyPayoutServiceTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="owner", password="pass")
        self.employee = EmployeeProfile.objects.create(
            employee_code="C001",
            employee_type=EmployeeProfile.EmployeeType.CAST,
            real_name="山田花子",
            display_name="ハナ",
            base_hourly_wage=3000,
        )

    def test_create_payout_applies_ten_percent_deduction(self):
        payout = DailyPayoutService.create_payout(
            employee=self.employee,
            payout_date=date(2026, 3, 21),
            requested_amount=10000,
            payment_method="cash",
            created_by=self.user,
        )
        self.assertEqual(payout.deducted_amount, 1000)
        self.assertEqual(payout.handed_amount, 9000)

    def test_cash_preparation_updates_same_business_date(self):
        first = CashPreparationService.prepare(
            business_date=date(2026, 3, 21),
            opening_cash_amount=50000,
            prepared_by=self.user,
            remarks="初回",
        )
        second = CashPreparationService.prepare(
            business_date=date(2026, 3, 21),
            opening_cash_amount=60000,
            prepared_by=self.user,
            remarks="更新",
        )
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(CashPreparation.objects.count(), 1)
        self.assertEqual(second.opening_cash_amount, 60000)

    def test_cash_collection_can_be_created(self):
        collection = CashCollection.objects.create(
            business_date=date(2026, 3, 21),
            collection_type=CashCollection.CollectionType.SAFE_DEPOSIT,
            amount=30000,
            remarks="途中回収",
            created_by=self.user,
        )
        self.assertEqual(collection.amount, 30000)
