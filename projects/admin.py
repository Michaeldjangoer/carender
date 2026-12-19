from django.contrib import admin

from .models import Project


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ("title", "owner", "visibility", "item_count", "created_at")
    list_filter = ("visibility", "created_at")
    search_fields = ("title", "summary", "owner__username")
    readonly_fields = ("slug", "created_at", "updated_at")
    date_hierarchy = "created_at"

    @admin.display(description="Items")
    def item_count(self, obj):
        return obj.items.count()
