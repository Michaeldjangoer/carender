from django.contrib import admin

from .models import Comment, Like, Post, PostImage


class PostImageInline(admin.TabularInline):
    model = PostImage
    extra = 0


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "kind",
        "project",
        "author",
        "is_draft",
        "created_at",
        "has_project_file",
    )
    list_filter = ("kind", "is_draft", "created_at", "project__visibility")
    search_fields = ("title", "description", "body", "author__username", "project__title")
    inlines = [PostImageInline]

    @admin.display(boolean=True, description="Project file")
    def has_project_file(self, obj):
        return bool(obj.project_file)


@admin.register(Like)
class LikeAdmin(admin.ModelAdmin):
    list_display = ("user", "post", "created_at")
    search_fields = ("user__username", "post__title")


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ("author", "post", "short_body", "created_at")
    search_fields = ("author__username", "post__title", "body")
    autocomplete_fields = ("post", "author")

    @admin.display(description="Comment")
    def short_body(self, obj):
        return obj.body[:60]
