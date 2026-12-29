
from django.contrib import admin

from .models import (
    Article,
    ArticleRevision,
    ArticleReview,
    ArticleReviewAssignment,
    EditorialAssignment,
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
        "review_round",
        "created_at",
    )
    list_filter = (
        "decision",
        "review_round",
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


@admin.register(EditorialAssignment)
class EditorialAssignmentAdmin(admin.ModelAdmin):
    list_display = (
        "profile",
        "division",
        "role",
        "assigned_by",
        "created_at",
        "is_active",
        "revoked_at",
        "revoked_by",
    )

    list_filter = (
        "role",
        "division",
        "revoked_at",
        "created_at",
    )

    search_fields = (
        "profile__display_name",
        "profile__user__username",
        "profile__user__email",
        "division__name",
        "assigned_by__username",
        "revoked_by__username",
    )

    list_select_related = (
        "profile",
        "profile__user",
        "division",
        "assigned_by",
        "revoked_by",
    )

    readonly_fields = (
        "profile",
        "division",
        "role",
        "assigned_by",
        "created_at",
        "revoked_at",
        "revoked_by",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ArticleReviewAssignment)
class ArticleReviewAssignmentAdmin(admin.ModelAdmin):
    list_display = (
        "article",
        "review_round",
        "reviewer",
        "assigned_by",
        "assigned_at",
    )

    list_filter = (
        "review_round",
        "assigned_at",
    )

    search_fields = (
        "article__title",
        "reviewer__display_name",
        "reviewer__user__username",
        "reviewer__user__email",
        "assigned_by__username",
    )

    list_select_related = (
        "article",
        "reviewer",
        "reviewer__user",
        "assigned_by",
    )

    readonly_fields = (
        "article",
        "review_round",
        "reviewer",
        "assigned_by",
        "assigned_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
