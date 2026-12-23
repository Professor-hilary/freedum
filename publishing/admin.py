
from django.contrib import admin

from .models import (
    Article,
    ArticleRevision,
    ArticleReview,
)


@admin.register(Article)
class ArticleAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "author",
        "organization",
        "division",
        "status",
        "published_at",
    )
    list_filter = (
        "status",
        "division",
        "organization",
    )
    search_fields = (
        "title",
        "summary",
        "body",
        "author__display_name",
    )
    # prepopulated_fields = {
    #     "slug": ("title",),
    # }
    readonly_fields = (
        "author",
        "organization",
        "division",
        "category",
        "tags",
        "title",
        "slug",
        "summary",
        "body",
        "status",
        "current_review_round",
        "published_at",
        "published_by",
        "created_at",
        "updated_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_view_permission(self, request, obj=None):
        return super().has_view_permission(request, obj)


@admin.register(ArticleRevision)
class ArticleRevisionAdmin(admin.ModelAdmin):
    list_display = (
        "article",
        "revision_number",
        "created_by",
        "created_at",
    )
    search_fields = (
        "article__title",
        "created_by__display_name",
    )
    readonly_fields = (
        "article",
        "revision_number",
        "title",
        "slug",
        "summary",
        "body",
        "division",
        "category",
        "organization",
        "tags",
        "created_by",
        "change_summary",
        "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ArticleReview)
class ArticleReviewAdmin(admin.ModelAdmin):
    list_display = (
        "article",
        "reviewer",
        "decision",
        "created_at",
    )
    list_filter = (
        "decision",
    )
    search_fields = (
        "article__title",
        "reviewer__display_name",
        "feedback",
    )
    readonly_fields = (
        "article",
        "review_round",
        "reviewer",
        "decision",
        "feedback",
        "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
