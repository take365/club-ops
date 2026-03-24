from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Sum

from core.services import NowService
from .models import CashClosing, CashPreparation, DailyPayout
from core.exceptions import ValidationError


class DailyPayoutService:
    DEFAULT_RATE = Decimal("10.00")

    @classmethod
    def create_payout(cls, *, employee, payout_date, requested_amount, payment_method, created_by, remarks=""):
        deducted_amount = int((Decimal(requested_amount) * Decimal("0.10")).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        handed_amount = requested_amount - deducted_amount
        return DailyPayout.objects.create(
            employee=employee,
            payout_date=payout_date,
            requested_amount=requested_amount,
            deduction_rate=cls.DEFAULT_RATE,
            deducted_amount=deducted_amount,
            handed_amount=handed_amount,
            payment_method=payment_method,
            remarks=remarks,
            created_by=created_by,
        )


class CashClosingService:
    @classmethod
    def close(cls, *, business_date, opening_cash_amount, actual_cash_amount, closed_by, remarks=""):
        from sales.models import SalesPayment

        cash_sales_amount = (
            SalesPayment.objects.filter(
                sales_slip__business_date=business_date,
                sales_slip__status="closed",
                payment_method="cash",
            ).aggregate(total=Sum("amount"))["total"]
            or 0
        )
        cash_daily_payout_amount = (
            DailyPayout.objects.filter(payout_date=business_date, payment_method="cash").aggregate(total=Sum("handed_amount"))["total"]
            or 0
        )
        from .models import EmployeeAdvance, ExpenseRecord

        cash_expense_amount = (
            ExpenseRecord.objects.filter(expense_date=business_date, payment_method="cash").aggregate(total=Sum("amount"))["total"]
            or 0
        )
        cash_advance_amount = (
            EmployeeAdvance.objects.filter(advance_date=business_date, funding_source="cash_register").aggregate(total=Sum("amount"))["total"]
            or 0
        )
        theoretical_cash_amount = opening_cash_amount + cash_sales_amount - cash_daily_payout_amount - cash_expense_amount - cash_advance_amount
        cash_difference_amount = actual_cash_amount - theoretical_cash_amount
        obj, _ = CashClosing.objects.update_or_create(
            business_date=business_date,
            defaults={
                "opening_cash_amount": opening_cash_amount,
                "cash_sales_amount": cash_sales_amount,
                "cash_daily_payout_amount": cash_daily_payout_amount,
                "cash_expense_amount": cash_expense_amount,
                "cash_advance_amount": cash_advance_amount,
                "theoretical_cash_amount": theoretical_cash_amount,
                "actual_cash_amount": actual_cash_amount,
                "cash_difference_amount": cash_difference_amount,
                "remarks": remarks,
                "closed_by": closed_by,
                "closed_at": NowService.now(),
            },
        )
        return obj


class CashPreparationService:
    @classmethod
    def prepare(cls, *, business_date, opening_cash_amount, prepared_by, remarks=""):
        obj, _ = CashPreparation.objects.update_or_create(
            business_date=business_date,
            defaults={
                "opening_cash_amount": opening_cash_amount,
                "remarks": remarks,
                "prepared_by": prepared_by,
                "prepared_at": NowService.now(),
            },
        )
        return obj
