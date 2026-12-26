from django.contrib import admin

from .models import Order, Product, ProductVideo
from .payments import registry_summary


class ProductVideoInline(admin.TabularInline):
    model = ProductVideo
    extra = 0


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        "display_title",
        "kind",
        "seller",
        "price",
        "currency",
        "is_active",
        "enabled_gateways_display",
        "created_at",
    )
    list_filter = ("kind", "currency", "is_active", "created_at")
    search_fields = ("title", "description", "seller__username", "post__title")
    autocomplete_fields = ("seller", "post")
    inlines = [ProductVideoInline]

    @admin.display(description="Title")
    def display_title(self, obj):
        return obj.display_title

    @admin.display(description="Enabled payment gateways")
    def enabled_gateways_display(self, obj=None):
        return registry_summary()


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "product_title",
        "buyer",
        "seller",
        "amount",
        "currency",
        "platform_fee",
        "payment_status",
        "payment_reference",
        "created_at",
    )
    list_filter = ("payment_status", "currency", "created_at")
    search_fields = (
        "product_title",
        "buyer__username",
        "seller__username",
        "seller_username",
        "payment_reference",
    )
    autocomplete_fields = ("buyer", "seller", "product")
    readonly_fields = (
        "id",
        "product_title",
        "product_kind",
        "amount",
        "currency",
        "platform_fee",
        "commission_rate",
        "seller_username",
        "enabled_gateways_display",
        "created_at",
        "updated_at",
    )

    @admin.display(description="Enabled payment gateways")
    def enabled_gateways_display(self, obj=None):
        return registry_summary()
