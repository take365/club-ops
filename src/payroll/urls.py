from django.urls import path

from core.views import maintenance_notice
from . import views


app_name = "payroll"

urlpatterns = [
    path("", lambda request: maintenance_notice(request, title="給与締め"), name="batch_list"),
    path("create/", views.create_batch, name="create_batch"),
    path("<int:pk>/", views.batch_detail, name="batch_detail"),
    path("<int:pk>/confirm/", views.confirm_batch, name="confirm_batch"),
]
