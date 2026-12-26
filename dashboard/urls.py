from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.index, name="index"),
    path(
        "posts/<int:pk>/toggle-hidden/",
        views.toggle_post_hidden,
        name="toggle_post_hidden",
    ),
    path(
        "products/<uuid:pk>/toggle-active/",
        views.toggle_product_active,
        name="toggle_product_active",
    ),
    path("contacts/", views.contact_list, name="contact_list"),
    path("contacts/<int:pk>/", views.contact_detail, name="contact_detail"),
    path(
        "contacts/<int:pk>/toggle-handled/",
        views.toggle_contact_handled,
        name="toggle_contact_handled",
    ),
]
