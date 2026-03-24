from django.contrib import admin

from .models import CashClosing, CashCollection, CashPreparation, DailyPayout, EmployeeAdvance, EmployeeDeduction, ExpenseRecord


@admin.register(DailyPayout)
class DailyPayoutAdmin(admin.ModelAdmin):
    list_display = ("employee", "payout_date", "requested_amount", "deducted_amount", "handed_amount", "payment_method")
    list_filter = ("payout_date", "payment_method")


@admin.register(EmployeeDeduction)
class EmployeeDeductionAdmin(admin.ModelAdmin):
    list_display = ("employee", "deduction_date", "deduction_type", "amount")


@admin.register(EmployeeAdvance)
class EmployeeAdvanceAdmin(admin.ModelAdmin):
    list_display = ("employee", "advance_date", "amount", "funding_source")


@admin.register(ExpenseRecord)
class ExpenseRecordAdmin(admin.ModelAdmin):
    list_display = ("expense_date", "category", "expense_subcategory", "amount", "payment_method", "description")
    list_filter = ("expense_date", "category", "expense_subcategory", "payment_method")


@admin.register(CashClosing)
class CashClosingAdmin(admin.ModelAdmin):
    list_display = ("business_date", "opening_cash_amount", "theoretical_cash_amount", "actual_cash_amount", "cash_difference_amount")


@admin.register(CashPreparation)
class CashPreparationAdmin(admin.ModelAdmin):
    list_display = ("business_date", "opening_cash_amount", "prepared_at", "prepared_by")


@admin.register(CashCollection)
class CashCollectionAdmin(admin.ModelAdmin):
    list_display = ("business_date", "collection_type", "amount", "created_by", "created_at")
