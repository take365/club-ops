from django.urls import path

from . import views


app_name = "sales"

urlpatterns = [
    path("floor/", views.floor_list, name="floor_list"),
    path("slips/create/", views.slip_create, name="slip_create"),
    path("slips/<int:pk>/", views.slip_detail, name="slip_detail"),
    path("slips/<int:pk>/items/add/", views.add_product_item, name="add_product_item"),
    path("slips/<int:pk>/extend/", views.extend_slip, name="extend_slip"),
    path("slips/<int:pk>/discount/", views.apply_discount, name="apply_discount"),
    path("slips/<int:pk>/checkout/", views.checkout_slip, name="checkout_slip"),
    path("slips/<int:pk>/cancel/", views.cancel_slip, name="cancel_slip"),
    path("slips/<int:pk>/cast-actions/", views.apply_cast_actions, name="apply_cast_actions"),
    path("slips/<int:pk>/seating/add/", views.add_seating_assignment, name="add_seating_assignment"),
    path("slips/<int:pk>/seating/<int:assignment_id>/remove/", views.remove_seating_assignment, name="remove_seating_assignment"),
    path("slips/<int:pk>/nominations/add/", views.add_nomination_item, name="add_nomination_item"),
]
