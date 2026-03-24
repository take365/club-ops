from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction

from audits.services import AuditLogService
from attendance.models import AttendanceRecord
from cashbook.models import DailyPayout, EmployeeDeduction
from core.services import NowService
from sales.models import SalesSlipItem

from .models import PayrollBatch, PayrollResult, PayrollResultLine


class PayrollCalculatorService:
    WITHHOLDING_RATE = Decimal("0.1021")

    @classmethod
    def calculate_employee(cls, *, employee, period_start, period_end):
        attendance_qs = AttendanceRecord.objects.filter(employee=employee, work_date__range=(period_start, period_end))
        worked_minutes = sum(record.worked_minutes or 0 for record in attendance_qs)
        hourly_pay_amount = int((Decimal(employee.base_hourly_wage) * Decimal(worked_minutes) / Decimal(60)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))

        daily_payout_total = sum(
            DailyPayout.objects.filter(employee=employee, payout_date__range=(period_start, period_end)).values_list("handed_amount", flat=True)
        )
        deduction_total = sum(
            EmployeeDeduction.objects.filter(employee=employee, deduction_date__range=(period_start, period_end)).values_list("amount", flat=True)
        )

        back_amount = 0
        sales_subtotal_amount = 0
        guarantee_rate = Decimal("0")
        guaranteed_amount = 0

        if employee.employee_type == "cast":
            cast_profile = getattr(employee, "cast_profile", None)
            guarantee_rate = cast_profile.sales_guarantee_rate if cast_profile else Decimal("0")
            item_qs = SalesSlipItem.objects.filter(
                employee=employee,
                sales_slip__business_date__range=(period_start, period_end),
                sales_slip__status="closed",
            ).select_related("product")
            for item in item_qs:
                sales_subtotal_amount += item.line_subtotal
                if item.product and item.product.is_back_target:
                    back_amount += cast_profile.back_fee_food_drink if cast_profile else 0
            guaranteed_amount = int((Decimal(sales_subtotal_amount) * (guarantee_rate / Decimal("100"))).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
            adopted_gross_amount = max(hourly_pay_amount + back_amount, guaranteed_amount)
        else:
            adopted_gross_amount = hourly_pay_amount

        taxable_base = max(adopted_gross_amount - 5000, 0)
        withholding_tax_amount = int((Decimal(taxable_base) * cls.WITHHOLDING_RATE).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        requested_total = sum(
            DailyPayout.objects.filter(employee=employee, payout_date__range=(period_start, period_end)).values_list("requested_amount", flat=True)
        )
        handed_total = daily_payout_total
        store_misc_income_amount = (requested_total - handed_total) - withholding_tax_amount
        final_payment_amount = adopted_gross_amount - daily_payout_total - deduction_total
        return {
            "employee_type": employee.employee_type,
            "worked_minutes": worked_minutes,
            "hourly_pay_amount": hourly_pay_amount,
            "back_amount": back_amount,
            "sales_subtotal_amount": sales_subtotal_amount,
            "guarantee_rate": guarantee_rate,
            "guaranteed_amount": guaranteed_amount,
            "adopted_gross_amount": adopted_gross_amount,
            "daily_payout_total": daily_payout_total,
            "deduction_total": deduction_total,
            "withholding_tax_amount": withholding_tax_amount,
            "store_misc_income_amount": store_misc_income_amount,
            "final_payment_amount": final_payment_amount,
        }


class PayrollBatchService:
    @classmethod
    @transaction.atomic
    def build_batch(cls, *, period_type, period_start, period_end, payment_date, created_by):
        from masters.models import EmployeeProfile

        batch = PayrollBatch.objects.create(
            period_type=period_type,
            period_start=period_start,
            period_end=period_end,
            payment_date=payment_date,
            created_by=created_by,
        )
        for employee in EmployeeProfile.objects.filter(is_active=True):
            result_data = PayrollCalculatorService.calculate_employee(
                employee=employee,
                period_start=period_start,
                period_end=period_end,
            )
            result = PayrollResult.objects.create(payroll_batch=batch, employee=employee, **result_data)
            PayrollResultLine.objects.bulk_create(
                [
                    PayrollResultLine(payroll_result=result, line_type="hourly", label="時給計算額", amount=result.hourly_pay_amount, sort_order=1),
                    PayrollResultLine(payroll_result=result, line_type="back", label="バック合計", amount=result.back_amount, sort_order=2),
                    PayrollResultLine(payroll_result=result, line_type="daily_payout", label="日払い合計", amount=-result.daily_payout_total, sort_order=3),
                    PayrollResultLine(payroll_result=result, line_type="deduction", label="天引き合計", amount=-result.deduction_total, sort_order=4),
                ]
            )
        return batch

    @classmethod
    @transaction.atomic
    def confirm_batch(cls, *, batch, confirmed_by):
        before = AuditLogService.serialize(batch)
        batch.status = PayrollBatch.Status.CONFIRMED
        batch.confirmed_by = confirmed_by
        batch.confirmed_at = NowService.now()
        batch.save(update_fields=["status", "confirmed_by", "confirmed_at", "updated_at"])
        AuditLogService.log(
            event_type="payroll_confirm",
            target_table="payroll_batch",
            target_id=batch.id,
            business_date=batch.period_end,
            before_data=before,
            after_data=AuditLogService.serialize(batch),
            reason="給与締め確定",
            operated_by=confirmed_by,
        )
        return batch
