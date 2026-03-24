from django.urls import path

from .views import AppLoginView, app_logout


urlpatterns = [
    path("login/", AppLoginView.as_view(), name="login"),
    path("logout/", app_logout, name="logout"),
]
