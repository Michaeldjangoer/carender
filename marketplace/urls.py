from django.urls import path

from . import views

app_name = "marketplace"

urlpatterns = [
    path("marketplace/", views.marketplace_list, name="list"),
    path("marketplace/p/<uuid:pk>/", views.product_detail, name="product_detail"),
    path("marketplace/p/<uuid:pk>/buy/", views.buy_product, name="buy"),
    path(
        "marketplace/orders/<uuid:pk>/checkout/",
        views.checkout,
        name="checkout",
    ),
    path("marketplace/orders/<uuid:pk>/pay/", views.pay_order, name="pay"),
    path(
        "marketplace/orders/<uuid:pk>/cancel/",
        views.cancel_purchase,
        name="cancel",
    ),
    path("marketplace/seller/", views.seller_dashboard, name="seller_dashboard"),
    path(
        "marketplace/seller/payment-options/",
        views.seller_payment_options,
        name="seller_payment_options",
    ),
    path("marketplace/sell/post/<int:pk>/", views.sell_post, name="sell_post"),
    path(
        "marketplace/sell/course/new/",
        views.course_create,
        name="course_create",
    ),
    path(
        "marketplace/manage/<uuid:pk>/",
        views.manage_product,
        name="manage_product",
    ),
]
