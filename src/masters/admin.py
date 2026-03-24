from django.contrib import admin

from .models import BoyProfile, CastProfile, EmployeeProfile, ExpenseCategory, OptionPrice, Product, RatePlan, TableMaster


@admin.register(EmployeeProfile)
class EmployeeProfileAdmin(admin.ModelAdmin):
    list_display = ("employee_code", "display_name", "employee_type", "display_order", "base_hourly_wage", "is_active")
    list_filter = ("employee_type", "is_active")
    search_fields = ("employee_code", "display_name", "real_name")


@admin.register(CastProfile)
class CastProfileAdmin(admin.ModelAdmin):
    list_display = ("employee", "sales_guarantee_rate", "back_fee_food_drink", "back_fee_honshi", "back_fee_douhan")


@admin.register(BoyProfile)
class BoyProfileAdmin(admin.ModelAdmin):
    list_display = ("employee",)


@admin.register(TableMaster)
class TableMasterAdmin(admin.ModelAdmin):
    list_display = ("table_code", "display_order", "is_active")
    list_editable = ("display_order", "is_active")


@admin.register(RatePlan)
class RatePlanAdmin(admin.ModelAdmin):
    list_display = ("name", "start_time", "amount_ex_tax", "duration_minutes", "is_active")


@admin.register(OptionPrice)
class OptionPriceAdmin(admin.ModelAdmin):
    list_display = ("name", "option_type", "amount_ex_tax", "is_active")


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("product_code", "name", "product_category", "is_back_target", "display_order", "is_active")
    list_filter = ("product_category", "is_back_target", "is_active")
    search_fields = ("product_code", "name")


@admin.register(ExpenseCategory)
class ExpenseCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "level", "parent", "mapped_cashbook_category", "display_order", "is_active")
    list_filter = ("level", "mapped_cashbook_category", "is_active")
    search_fields = ("code", "name")
