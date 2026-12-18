from django.contrib import admin

from .models import Like, Post, PostImage


class PostImageInline(admin.TabularInline):
    model = PostImage
    extra = 0


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ("title", "author", "created_at", "has_project_file")
    list_filter = ("created_at",)
    search_fields = ("title", "description", "author__username")
    inlines = [PostImageInline]

    @admin.display(boolean=True, description="Project file")
    def has_project_file(self, obj):
        return bool(obj.project_file)


@admin.register(Like)
class LikeAdmin(admin.ModelAdmin):
    list_display = ("user", "post", "created_at")
    search_fields = ("user__username", "post__title")
