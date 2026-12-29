from django.contrib import admin

from .models import (
    Category,
    Follow,
    Notification,
    Post,
    PostBookmark,
    PostReport,
    Profile,
    Tag,
)


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ("title", "author", "status", "category", "created_at", "updated_at")
    list_filter = ("status", "category", "created_at")
    search_fields = ("title", "body", "author__username")


@admin.register(PostBookmark)
class PostBookmarkAdmin(admin.ModelAdmin):
    list_display = ("post", "user", "created_at")
    list_select_related = ("post", "user")
    search_fields = ("post__title", "user__username")


admin.site.register(Category)
admin.site.register(Tag)
admin.site.register(Profile)
admin.site.register(Follow)
admin.site.register(Notification)
admin.site.register(PostReport)
