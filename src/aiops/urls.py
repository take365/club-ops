from django.urls import path

from . import views


app_name = "aiops"

urlpatterns = [
    path("settings/", views.settings_view, name="settings"),
    path("interpret/", views.interpret, name="interpret"),
    path("execute/", views.execute, name="execute"),
    path("tts/", views.tts, name="tts"),
]
