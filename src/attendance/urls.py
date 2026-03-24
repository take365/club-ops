from django.urls import path

from . import views


app_name = "attendance"

urlpatterns = [
    path("status/", views.status_board, name="status_board"),
    path("employees/<int:employee_id>/action/", views.apply_employee_action, name="apply_employee_action"),
]
