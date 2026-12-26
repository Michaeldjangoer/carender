from django.contrib import admin

from .models import Follow, Profile


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "display_name",
        "headline",
        "payment_mode",
        "enabled_gateways_display",
        "masked_card",
        "masked_iban",
        "created_at",
    )
    search_fields = ("user__username", "display_name", "headline")
    exclude = ("enabled_gateways", "bank_card_number", "bank_iban")
    readonly_fields = (
        "enabled_gateways_display",
        "masked_card",
        "masked_iban",
    )

    @admin.display(description="Allowed gateways")
    def enabled_gateways_display(self, obj=None):
        names = list(getattr(obj, "enabled_gateways", None) or [])
        if not names:
            return "Platform default"
        return ", ".join(str(name) for name in names)

    @admin.display(description="Bank card")
    def masked_card(self, obj):
        return obj.masked_bank_card or "-"

    @admin.display(description="IBAN")
    def masked_iban(self, obj):
        return obj.masked_bank_iban or "-"


@admin.register(Follow)
class FollowAdmin(admin.ModelAdmin):
    list_display = ("follower", "following", "created_at")
    search_fields = ("follower__username", "following__username")
