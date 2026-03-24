from django.urls import path

from . import views


app_name = "cashbook"

urlpatterns = [
    path("", views.operations, name="operations"),
    path("sales/", views.daily_sales_list, name="daily_sales_list"),
    path("preparation/create/", views.create_cash_preparation, name="create_cash_preparation"),
    path("collections/create/", views.create_cash_collection, name="create_cash_collection"),
    path("daily-payouts/create/", views.create_daily_payout, name="create_daily_payout"),
    path("advances/create/", views.create_employee_advance, name="create_employee_advance"),
    path("deductions/create/", views.create_employee_deduction, name="create_employee_deduction"),
    path("expenses/create/", views.create_expense, name="create_expense"),
    path("cash-closing/create/", views.create_cash_closing, name="create_cash_closing"),
]
