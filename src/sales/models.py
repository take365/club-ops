from django.conf import settings
from django.db import models

from core.models import TimeStampedModel
from core.services import NowService


def current_recorded_at():
    return NowService.now()


class SalesSlip(TimeStampedModel):
    class Status(models.TextChoices):
        OPEN = "open", "会計中"
        CHECKOUT = "checkout", "会計画面"
        CLOSED = "closed", "会計確定"
        CANCELLED = "cancelled", "取消"

    slip_no = models.CharField(max_length=30, unique=True)
    business_date = models.DateField()
    table = models.ForeignKey("masters.TableMaster", on_delete=models.PROTECT, related_name="sales_slips")
    guest_count = models.PositiveIntegerField()
    started_at = models.DateTimeField()
    planned_end_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    subtotal_amount = models.PositiveIntegerField(default=0)
    tax_amount = models.PositiveIntegerField(default=0)
    card_fee_amount = models.PositiveIntegerField(default=0)
    regular_total_amount = models.PositiveIntegerField(default=0)
    final_total_amount = models.PositiveIntegerField(default=0)
    extension_minutes = models.PositiveIntegerField(default=0)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_sales_slips")
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="closed_sales_slips")
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-business_date", "-started_at"]

    def __str__(self):
        return self.slip_no


class SalesSlipItem(TimeStampedModel):
    class ItemType(models.TextChoices):
        SET = "set", "セット"
        EXTENSION = "extension", "延長"
        HONSHI = "honshi", "本指名"
        JONAI = "jonai", "場内指名"
        DOUHAN = "douhan", "同伴"
        DRINK = "drink", "ドリンク"

    sales_slip = models.ForeignKey(SalesSlip, on_delete=models.CASCADE, related_name="items")
    item_type = models.CharField(max_length=30, choices=ItemType.choices)
    product = models.ForeignKey("masters.Product", null=True, blank=True, on_delete=models.PROTECT, related_name="sales_slip_items")
    employee = models.ForeignKey("masters.EmployeeProfile", null=True, blank=True, on_delete=models.PROTECT, related_name="sales_slip_items")
    item_name = models.CharField(max_length=100)
    unit_price_ex_tax = models.PositiveIntegerField()
    quantity = models.PositiveIntegerField(default=1)
    line_subtotal = models.PositiveIntegerField()
    recorded_at = models.DateTimeField(default=current_recorded_at)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "id"]

    def __str__(self):
        return f"{self.sales_slip} {self.item_name}"


class SalesPayment(TimeStampedModel):
    class PaymentMethod(models.TextChoices):
        CASH = "cash", "現金"
        CARD = "card", "カード"

    sales_slip = models.ForeignKey(SalesSlip, on_delete=models.CASCADE, related_name="payments")
    payment_method = models.CharField(max_length=20, choices=PaymentMethod.choices)
    amount = models.PositiveIntegerField()
    card_company_fee_amount = models.PositiveIntegerField(default=0)


class SalesDiscount(TimeStampedModel):
    class ReasonCategory(models.TextChoices):
        ROUNDING = "rounding", "端数カット"
        SERVICE = "service", "常連サービス"
        COUPON = "coupon", "割引券"
        OTHER = "other", "その他"

    sales_slip = models.OneToOneField(SalesSlip, on_delete=models.CASCADE, related_name="discount")
    regular_total_amount = models.PositiveIntegerField()
    discount_amount = models.PositiveIntegerField()
    final_total_amount = models.PositiveIntegerField()
    reason_category = models.CharField(max_length=50, choices=ReasonCategory.choices)
    reason_text = models.CharField(max_length=255)
    operated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="sales_discounts")
    operated_at = models.DateTimeField()


class SeatingAssignment(TimeStampedModel):
    sales_slip = models.ForeignKey(SalesSlip, on_delete=models.CASCADE, related_name="seating_assignments")
    employee = models.ForeignKey("masters.EmployeeProfile", on_delete=models.PROTECT, related_name="seating_assignments")
    assigned_at = models.DateTimeField()
    unassigned_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_seating_assignments")
