from django.contrib import admin

from .models import SalesDiscount, SalesPayment, SalesSlip, SalesSlipItem, SeatingAssignment


class SalesSlipItemInline(admin.TabularInline):
    model = SalesSlipItem
    extra = 0


class SalesPaymentInline(admin.TabularInline):
    model = SalesPayment
    extra = 0


@admin.register(SalesSlip)
class SalesSlipAdmin(admin.ModelAdmin):
    list_display = ("slip_no", "business_date", "table", "guest_count", "status", "final_total_amount", "planned_end_at")
    list_filter = ("business_date", "status", "table")
    search_fields = ("slip_no", "table__table_code")
    inlines = (SalesSlipItemInline, SalesPaymentInline)


@admin.register(SalesSlipItem)
class SalesSlipItemAdmin(admin.ModelAdmin):
    list_display = ("sales_slip", "item_type", "item_name", "quantity", "line_subtotal", "employee")
    list_filter = ("item_type",)


@admin.register(SalesPayment)
class SalesPaymentAdmin(admin.ModelAdmin):
    list_display = ("sales_slip", "payment_method", "amount", "card_company_fee_amount")


@admin.register(SalesDiscount)
class SalesDiscountAdmin(admin.ModelAdmin):
    list_display = ("sales_slip", "discount_amount", "final_total_amount", "reason_category", "operated_at")


@admin.register(SeatingAssignment)
class SeatingAssignmentAdmin(admin.ModelAdmin):
    list_display = ("sales_slip", "employee", "assigned_at", "unassigned_at")

