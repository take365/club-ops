from django.conf import settings
from django.db import models

from core.models import TimeStampedModel


class PayrollBatch(TimeStampedModel):
    class PeriodType(models.TextChoices):
        FIRST_HALF = "first_half", "前半"
        SECOND_HALF = "second_half", "後半"

    class Status(models.TextChoices):
        DRAFT = "draft", "下書き"
        CONFIRMED = "confirmed", "確定"

    period_type = models.CharField(max_length=20, choices=PeriodType.choices)
    period_start = models.DateField()
    period_end = models.DateField()
    payment_date = models.DateField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_payroll_batches")
    confirmed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="confirmed_payroll_batches")
    confirmed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-period_start", "-created_at"]


class PayrollResult(TimeStampedModel):
    payroll_batch = models.ForeignKey(PayrollBatch, on_delete=models.CASCADE, related_name="results")
    employee = models.ForeignKey("masters.EmployeeProfile", on_delete=models.PROTECT, related_name="payroll_results")
    employee_type = models.CharField(max_length=20)
    worked_minutes = models.PositiveIntegerField(default=0)
    hourly_pay_amount = models.PositiveIntegerField(default=0)
    back_amount = models.PositiveIntegerField(default=0)
    sales_subtotal_amount = models.PositiveIntegerField(default=0)
    guarantee_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    guaranteed_amount = models.PositiveIntegerField(default=0)
    adopted_gross_amount = models.PositiveIntegerField(default=0)
    daily_payout_total = models.PositiveIntegerField(default=0)
    deduction_total = models.PositiveIntegerField(default=0)
    withholding_tax_amount = models.PositiveIntegerField(default=0)
    store_misc_income_amount = models.IntegerField(default=0)
    final_payment_amount = models.IntegerField(default=0)


class PayrollResultLine(TimeStampedModel):
    payroll_result = models.ForeignKey(PayrollResult, on_delete=models.CASCADE, related_name="lines")
    line_type = models.CharField(max_length=30)
    label = models.CharField(max_length=100)
    amount = models.IntegerField()
    reference_id = models.BigIntegerField(null=True, blank=True)
    sort_order = models.PositiveIntegerField(default=0)
