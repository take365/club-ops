from django.contrib import admin

from .models import PayrollBatch, PayrollResult, PayrollResultLine


class PayrollResultLineInline(admin.TabularInline):
    model = PayrollResultLine
    extra = 0


@admin.register(PayrollBatch)
class PayrollBatchAdmin(admin.ModelAdmin):
    list_display = ("period_type", "period_start", "period_end", "payment_date", "status")
    list_filter = ("period_type", "status")


@admin.register(PayrollResult)
class PayrollResultAdmin(admin.ModelAdmin):
    list_display = ("payroll_batch", "employee", "adopted_gross_amount", "daily_payout_total", "deduction_total", "final_payment_amount")
    inlines = (PayrollResultLineInline,)

