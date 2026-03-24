from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from uuid import uuid4

from django.db import transaction
from django.db.models import Max, Sum
from django.utils import timezone

from audits.services import AuditLogService
from core.exceptions import InvalidSlipStateError, ValidationError
from core.services import BusinessDateService, NowService
from masters.models import OptionPrice, RatePlan
from attendance.services import AttendanceStatusService

from .models import SalesDiscount, SalesPayment, SalesSlip, SalesSlipItem, SeatingAssignment


class RatePlanResolver:
    @staticmethod
    def resolve(at_time):
        plans = list(RatePlan.objects.filter(is_active=True).order_by("start_time"))
        if not plans:
            raise ValidationError("有効な料金プランがありません。")
        current_time = timezone.localtime(at_time).time()
        selected = plans[0]
        for plan in plans:
            if plan.start_time <= current_time:
                selected = plan
        return selected


class SlipCalculatorService:
    TAX_RATE = Decimal("0.20")
    CUSTOMER_CARD_FEE_RATE = Decimal("0.10")
    CARD_COMPANY_FEE_RATE = Decimal("0.035")

    @classmethod
    def calculate(cls, slip):
        subtotal = slip.items.aggregate(total=Sum("line_subtotal"))["total"] or 0
        tax_amount = int((Decimal(subtotal) * cls.TAX_RATE).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        regular_total = subtotal + tax_amount
        card_fee_amount = slip.card_fee_amount or 0
        discounted_total = slip.discount.final_total_amount if hasattr(slip, "discount") else regular_total
        final_total = discounted_total + card_fee_amount
        return {
            "subtotal_amount": subtotal,
            "tax_amount": tax_amount,
            "regular_total_amount": regular_total,
            "final_total_amount": final_total,
        }

    @classmethod
    def refresh_totals(cls, slip):
        values = cls.calculate(slip)
        for key, value in values.items():
            setattr(slip, key, value)
        slip.save(update_fields=[*values.keys(), "updated_at"])
        return slip


class SlipBuilderService:
    @classmethod
    @transaction.atomic
    def create_slip(cls, *, table, guest_count, started_at, created_by, initial_set_count=1):
        if initial_set_count < 1:
            raise ValidationError("予定時間が不正です。")
        business_date = BusinessDateService.resolve(started_at)
        planned_end_at = started_at
        slip = SalesSlip.objects.create(
            slip_no=f"SLIP-{uuid4().hex[:8].upper()}",
            business_date=business_date,
            table=table,
            guest_count=guest_count,
            started_at=started_at,
            planned_end_at=started_at,
            created_by=created_by,
        )
        current_at = started_at
        for index in range(initial_set_count):
            rate_plan = RatePlanResolver.resolve(current_at)
            SalesSlipItem.objects.create(
                sales_slip=slip,
                item_type=SalesSlipItem.ItemType.SET,
                item_name=rate_plan.name,
                unit_price_ex_tax=rate_plan.amount_ex_tax,
                quantity=1,
                line_subtotal=rate_plan.amount_ex_tax,
                sort_order=index + 1,
            )
            current_at += timedelta(minutes=rate_plan.duration_minutes)
            planned_end_at = current_at
        slip.planned_end_at = planned_end_at
        slip.save(update_fields=["planned_end_at", "updated_at"])
        return SlipCalculatorService.refresh_totals(slip)

    @classmethod
    @transaction.atomic
    def add_product_item(cls, *, slip, product, quantity, employee=None):
        if slip.status != SalesSlip.Status.OPEN:
            raise InvalidSlipStateError("編集中の伝票にのみ商品追加できます。")
        sort_order = (slip.items.aggregate(max_sort=Max("sort_order"))["max_sort"] or 0) + 1
        item = SalesSlipItem.objects.create(
            sales_slip=slip,
            item_type=SalesSlipItem.ItemType.DRINK,
            product=product,
            employee=employee,
            item_name=product.name,
            unit_price_ex_tax=product.unit_price_ex_tax,
            quantity=quantity,
            line_subtotal=product.unit_price_ex_tax * quantity,
            sort_order=sort_order,
        )
        SlipCalculatorService.refresh_totals(slip)
        return item


class SeatingService:
    @classmethod
    @transaction.atomic
    def assign(cls, *, slip, employee, assigned_at, created_by):
        if slip.status != SalesSlip.Status.OPEN:
            raise InvalidSlipStateError("編集中の伝票にのみキャストを追加できます。")
        if slip.seating_assignments.filter(employee=employee, unassigned_at__isnull=True).exists():
            raise ValidationError("そのキャストはすでに在席中です。")
        assignment = SeatingAssignment.objects.create(
            sales_slip=slip,
            employee=employee,
            assigned_at=assigned_at,
            created_by=created_by,
        )
        try:
            AttendanceStatusService.set_status(
                employee=employee,
                status="serving",
                related_sales_slip=slip,
                operated_by=created_by,
            )
        except ValidationError:
            pass
        return assignment

    @classmethod
    @transaction.atomic
    def unassign(cls, *, assignment, operated_at, operated_by=None):
        if assignment.unassigned_at:
            raise ValidationError("そのキャストはすでにOUT済みです。")
        assignment.unassigned_at = operated_at
        assignment.save(update_fields=["unassigned_at", "updated_at"])
        other_active_assignment = (
            SeatingAssignment.objects.filter(
                employee=assignment.employee,
                unassigned_at__isnull=True,
                sales_slip__status__in=[SalesSlip.Status.OPEN, SalesSlip.Status.CHECKOUT],
            )
            .exclude(pk=assignment.pk)
            .select_related("sales_slip")
            .order_by("-assigned_at", "-id")
            .first()
        )
        status_operator = operated_by or assignment.created_by
        try:
            if other_active_assignment:
                AttendanceStatusService.set_status(
                    employee=assignment.employee,
                    status="serving",
                    related_sales_slip=other_active_assignment.sales_slip,
                    operated_by=status_operator,
                )
            else:
                AttendanceStatusService.set_status(
                    employee=assignment.employee,
                    status="waiting",
                    operated_by=status_operator,
                )
        except ValidationError:
            pass
        return assignment


class NominationService:
    ITEM_LABELS = {
        SalesSlipItem.ItemType.HONSHI: "本指名",
        SalesSlipItem.ItemType.JONAI: "場内指名",
        SalesSlipItem.ItemType.DOUHAN: "同伴",
    }

    @classmethod
    @transaction.atomic
    def add_item(cls, *, slip, item_type, employee=None):
        if slip.status != SalesSlip.Status.OPEN:
            raise InvalidSlipStateError("編集中の伝票にのみ指名を追加できます。")
        if item_type not in cls.ITEM_LABELS:
            raise ValidationError("追加できない種別です。")
        option_price = OptionPrice.objects.filter(option_type=item_type, is_active=True).first()
        if not option_price:
            raise ValidationError("対象の料金マスタがありません。")
        existing = slip.items.filter(item_type=item_type)
        if employee:
            existing = existing.filter(employee=employee)
        if existing.exists():
            raise ValidationError("その指名はすでに追加されています。")
        sort_order = (slip.items.aggregate(max_sort=Max("sort_order"))["max_sort"] or 0) + 1
        item_name = cls.ITEM_LABELS[item_type]
        if employee and item_type != SalesSlipItem.ItemType.DOUHAN:
            item_name = f"{item_name} {employee.display_name}"
        item = SalesSlipItem.objects.create(
            sales_slip=slip,
            item_type=item_type,
            employee=employee,
            item_name=item_name,
            unit_price_ex_tax=option_price.amount_ex_tax,
            quantity=1,
            line_subtotal=option_price.amount_ex_tax,
            sort_order=sort_order,
        )
        SlipCalculatorService.refresh_totals(slip)
        return item


class ExtensionService:
    @classmethod
    @transaction.atomic
    def extend(cls, *, slip, extension_minutes, operated_by):
        if slip.status != SalesSlip.Status.OPEN:
            raise InvalidSlipStateError("編集中の伝票にのみ延長できます。")
        base_at = slip.planned_end_at or slip.started_at
        rate_plan = RatePlanResolver.resolve(base_at)
        price_per_minute = Decimal(rate_plan.amount_ex_tax) / Decimal(rate_plan.duration_minutes)
        line_subtotal = int((price_per_minute * Decimal(extension_minutes)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        sort_order = slip.items.count() + 1
        SalesSlipItem.objects.create(
            sales_slip=slip,
            item_type=SalesSlipItem.ItemType.EXTENSION,
            item_name=f"延長 {extension_minutes}分",
            unit_price_ex_tax=line_subtotal,
            quantity=1,
            line_subtotal=line_subtotal,
            sort_order=sort_order,
        )
        slip.extension_minutes += extension_minutes
        slip.planned_end_at = (slip.planned_end_at or slip.started_at) + timedelta(minutes=extension_minutes)
        slip.save(update_fields=["extension_minutes", "planned_end_at", "updated_at"])
        return SlipCalculatorService.refresh_totals(slip)


class DiscountService:
    ROUNDING_CANDIDATE_UNITS = (10, 100, 1000, 5000, 10000)
    ROUNDING_MAX_RATE = Decimal("0.10")

    @classmethod
    def suggest_rounding_amount(cls, base_amount):
        base_amount = int(base_amount or 0)
        if base_amount <= 0:
            return 0
        max_discount = Decimal(base_amount) * cls.ROUNDING_MAX_RATE
        candidates = []
        for unit in cls.ROUNDING_CANDIDATE_UNITS:
            rounded_amount = (base_amount // unit) * unit
            discount_amount = base_amount - rounded_amount
            if discount_amount <= 0:
                continue
            if Decimal(discount_amount) <= max_discount:
                candidates.append(discount_amount)
        return max(candidates, default=0)

    @classmethod
    @transaction.atomic
    def apply_discount(cls, *, slip, final_total_amount=None, discount_amount=None, reason_category, reason_text, operated_by):
        before = AuditLogService.serialize(slip)
        regular_total_amount = slip.regular_total_amount + slip.card_fee_amount
        has_final = final_total_amount is not None
        has_discount = discount_amount is not None
        if has_final == has_discount:
            raise ValidationError("最終金額または値引き額のどちらか一方だけを指定してください。")
        if reason_category == SalesDiscount.ReasonCategory.OTHER and not reason_text:
            raise ValidationError("理由区分がその他の場合は理由詳細が必須です。")
        if final_total_amount is None:
            final_total_amount = regular_total_amount - discount_amount
        if discount_amount is None:
            discount_amount = regular_total_amount - final_total_amount
        SalesDiscount.objects.update_or_create(
            sales_slip=slip,
            defaults={
                "regular_total_amount": regular_total_amount,
                "discount_amount": discount_amount,
                "final_total_amount": final_total_amount,
                "reason_category": reason_category,
                "reason_text": reason_text,
                "operated_by": operated_by,
                "operated_at": NowService.now(),
            },
        )
        slip.final_total_amount = final_total_amount
        slip.save(update_fields=["final_total_amount", "updated_at"])
        AuditLogService.log(
            event_type="sales_discount",
            target_table="sales_slip",
            target_id=slip.id,
            business_date=slip.business_date,
            before_data=before,
            after_data=AuditLogService.serialize(slip),
            reason=reason_text,
            operated_by=operated_by,
        )
        return slip

    @classmethod
    @transaction.atomic
    def apply_breakdown(
        cls,
        *,
        slip,
        rounding_amount=0,
        service_amount=0,
        coupon_amount=0,
        other_amount=0,
        other_reason_text="",
        operated_by,
    ):
        breakdown = {
            SalesDiscount.ReasonCategory.ROUNDING: int(rounding_amount or 0),
            SalesDiscount.ReasonCategory.SERVICE: int(service_amount or 0),
            SalesDiscount.ReasonCategory.COUPON: int(coupon_amount or 0),
            SalesDiscount.ReasonCategory.OTHER: int(other_amount or 0),
        }
        total_discount = sum(breakdown.values())
        if breakdown[SalesDiscount.ReasonCategory.OTHER] and not other_reason_text:
            raise ValidationError("その他の値引きには理由詳細が必要です。")
        if total_discount == 0:
            if hasattr(slip, "discount"):
                slip.discount.delete()
            slip.final_total_amount = slip.regular_total_amount + (slip.card_fee_amount or 0)
            slip.save(update_fields=["final_total_amount", "updated_at"])
            return slip

        active_categories = [category for category, amount in breakdown.items() if amount > 0]
        if len(active_categories) == 1 and active_categories[0] != SalesDiscount.ReasonCategory.OTHER:
            reason_category = active_categories[0]
            reason_text = ""
        else:
            reason_category = SalesDiscount.ReasonCategory.OTHER
            summary_parts = []
            labels = dict(SalesDiscount.ReasonCategory.choices)
            for category, amount in breakdown.items():
                if amount > 0:
                    summary_parts.append(f"{labels[category]}:{amount}")
            if other_reason_text:
                summary_parts.append(other_reason_text)
            reason_text = " / ".join(summary_parts)

        return cls.apply_discount(
            slip=slip,
            discount_amount=total_discount,
            reason_category=reason_category,
            reason_text=reason_text,
            operated_by=operated_by,
        )


class CheckoutService:
    @classmethod
    @transaction.atomic
    def checkout(cls, *, slip, cash_amount, card_amount, apply_customer_card_fee, operated_by):
        if slip.status not in {SalesSlip.Status.OPEN, SalesSlip.Status.CHECKOUT}:
            raise InvalidSlipStateError("この伝票は会計確定できません。")
        before = AuditLogService.serialize(slip)
        discounted_total = slip.discount.final_total_amount if hasattr(slip, "discount") else slip.regular_total_amount
        card_fee_amount = 0
        if apply_customer_card_fee and card_amount > 0:
            card_fee_amount = int(
                (Decimal(discounted_total) * SlipCalculatorService.CUSTOMER_CARD_FEE_RATE).quantize(
                    Decimal("1"),
                    rounding=ROUND_HALF_UP,
                )
            )
        slip.card_fee_amount = card_fee_amount
        SlipCalculatorService.refresh_totals(slip)
        expected_total = slip.final_total_amount
        if cash_amount + card_amount != expected_total:
            raise ValidationError("現金とカードの合計が請求総額と一致しません。")
        slip.payments.all().delete()
        if cash_amount:
            SalesPayment.objects.create(sales_slip=slip, payment_method=SalesPayment.PaymentMethod.CASH, amount=cash_amount)
        if card_amount:
            company_fee = int((Decimal(card_amount) * SlipCalculatorService.CARD_COMPANY_FEE_RATE).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
            SalesPayment.objects.create(
                sales_slip=slip,
                payment_method=SalesPayment.PaymentMethod.CARD,
                amount=card_amount,
                card_company_fee_amount=company_fee,
            )
        operated_at = NowService.now()
        for assignment in slip.seating_assignments.filter(unassigned_at__isnull=True).select_related("employee"):
            SeatingService.unassign(
                assignment=assignment,
                operated_at=operated_at,
                operated_by=operated_by,
            )
        slip.status = SalesSlip.Status.CLOSED
        slip.closed_by = operated_by
        slip.closed_at = operated_at
        slip.save(update_fields=["status", "closed_by", "closed_at", "card_fee_amount", "updated_at"])
        AuditLogService.log(
            event_type="sales_checkout",
            target_table="sales_slip",
            target_id=slip.id,
            business_date=slip.business_date,
            before_data=before,
            after_data=AuditLogService.serialize(slip),
            reason="会計確定",
            operated_by=operated_by,
        )
        return slip


class CancellationService:
    @classmethod
    @transaction.atomic
    def cancel_slip(cls, *, slip, reason, operated_by):
        if not reason:
            raise ValidationError("取消理由は必須です。")
        before = AuditLogService.serialize(slip)
        slip.status = SalesSlip.Status.CANCELLED
        slip.save(update_fields=["status", "updated_at"])
        AuditLogService.log(
            event_type="sales_cancel",
            target_table="sales_slip",
            target_id=slip.id,
            business_date=slip.business_date,
            before_data=before,
            after_data=AuditLogService.serialize(slip),
            reason=reason,
            operated_by=operated_by,
        )
        return slip
