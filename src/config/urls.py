"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.http import HttpResponse
from django.urls import include, path

from core.views import demo_time_advance, demo_time_jump_next_day, demo_time_reset, maintenance_notice, system_intro
from sales.views import floor_list


def healthcheck(_request):
    return HttpResponse("ok")

urlpatterns = [
    path("healthz/", healthcheck, name="healthcheck"),
    path("", floor_list, name="dashboard"),
    path("intro/", system_intro, name="system_intro"),
    path("payroll-maintenance/", lambda request: maintenance_notice(request, title="給与締め"), name="payroll_maintenance"),
    path("admin-maintenance/", lambda request: maintenance_notice(request, title="管理画面"), name="admin_maintenance"),
    path("demo-time/advance/<int:minutes>/", demo_time_advance, name="demo_time_advance"),
    path("demo-time/jump-next-day/", demo_time_jump_next_day, name="demo_time_jump_next_day"),
    path("demo-time/reset/", demo_time_reset, name="demo_time_reset"),
    path("admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("ai/", include("aiops.urls")),
    path("attendance/", include("attendance.urls")),
    path("sales/", include("sales.urls")),
    path("cashbook/", include("cashbook.urls")),
    path("payroll/", include("payroll.urls")),
]
