from django.conf import settings
from django.db import models

from core.models import TimeStampedModel
from core.services import NowService


def current_operation_at():
    return NowService.now()


class DailyPayout(TimeStampedModel):
    class PaymentMethod(models.TextChoices):
        CASH = "cash", "現金"
        TRANSFER = "transfer", "振込"

    employee = models.ForeignKey("masters.EmployeeProfile", on_delete=models.PROTECT, related_name="daily_payouts")
    payout_date = models.DateField()
    requested_amount = models.PositiveIntegerField()
    deduction_rate = models.DecimalField(max_digits=5, decimal_places=2, default=10.00)
    deducted_amount = models.PositiveIntegerField()
    handed_amount = models.PositiveIntegerField()
    payment_method = models.CharField(max_length=20, choices=PaymentMethod.choices)
    remarks = models.TextField(blank=True)
    operation_at = models.DateTimeField(default=current_operation_at)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="daily_payouts")


class EmployeeDeduction(TimeStampedModel):
    class DeductionType(models.TextChoices):
        HAIR_MAKE = "hair_make", "ヘアメイク"
        TRANSPORT = "transport", "送り"
        LATE_FEE = "late_fee", "遅刻関連"
        OTHER = "other", "その他"

    employee = models.ForeignKey("masters.EmployeeProfile", on_delete=models.PROTECT, related_name="employee_deductions")
    deduction_date = models.DateField()
    deduction_type = models.CharField(max_length=30, choices=DeductionType.choices)
    amount = models.PositiveIntegerField()
    remarks = models.TextField(blank=True)
    operation_at = models.DateTimeField(default=current_operation_at)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="employee_deductions")


class EmployeeAdvance(TimeStampedModel):
    class FundingSource(models.TextChoices):
        CASH_REGISTER = "cash_register", "レジ現金"
        OWNER_TRANSFER = "owner_transfer", "オーナー立替"

    employee = models.ForeignKey("masters.EmployeeProfile", on_delete=models.PROTECT, related_name="employee_advances")
    advance_date = models.DateField()
    amount = models.PositiveIntegerField()
    funding_source = models.CharField(max_length=30, choices=FundingSource.choices)
    remarks = models.TextField(blank=True)
    operation_at = models.DateTimeField(default=current_operation_at)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="employee_advances")


class ExpenseRecord(TimeStampedModel):
    class Category(models.TextChoices):
        PURCHASE = "purchase", "仕入れ"
        TAX = "tax", "税金"
        MISC = "misc", "雑費"

    class PaymentMethod(models.TextChoices):
        CASH = "cash", "現金"
        TRANSFER = "transfer", "振込"

    expense_date = models.DateField()
    category = models.CharField(max_length=30, choices=Category.choices)
    expense_subcategory = models.ForeignKey(
        "masters.ExpenseCategory",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="expense_records",
    )
    amount = models.PositiveIntegerField()
    payment_method = models.CharField(max_length=20, choices=PaymentMethod.choices)
    description = models.CharField(max_length=255)
    operation_at = models.DateTimeField(default=current_operation_at)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="expense_records")


class CashClosing(TimeStampedModel):
    business_date = models.DateField(unique=True)
    opening_cash_amount = models.PositiveIntegerField()
    cash_sales_amount = models.PositiveIntegerField(default=0)
    cash_daily_payout_amount = models.PositiveIntegerField(default=0)
    cash_expense_amount = models.PositiveIntegerField(default=0)
    cash_advance_amount = models.PositiveIntegerField(default=0)
    theoretical_cash_amount = models.IntegerField()
    actual_cash_amount = models.IntegerField()
    cash_difference_amount = models.IntegerField()
    remarks = models.TextField(blank=True)
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="cash_closings")
    closed_at = models.DateTimeField()


class CashPreparation(TimeStampedModel):
    business_date = models.DateField(unique=True)
    opening_cash_amount = models.PositiveIntegerField()
    remarks = models.CharField(max_length=255, blank=True)
    prepared_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="cash_preparations")
    prepared_at = models.DateTimeField()


class CashCollection(TimeStampedModel):
    class CollectionType(models.TextChoices):
        SAFE_DEPOSIT = "safe_deposit", "金庫投入"
        OWNER_PICKUP = "owner_pickup", "オーナー回収"
        OTHER = "other", "その他"

    business_date = models.DateField()
    collection_type = models.CharField(max_length=30, choices=CollectionType.choices)
    amount = models.PositiveIntegerField()
    remarks = models.CharField(max_length=255, blank=True)
    operation_at = models.DateTimeField(default=current_operation_at)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="cash_collections")
