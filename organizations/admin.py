
from django.contrib import admin

from .models import (
    Membership,
    Organization,
    OrganizationVerificationEvent,
)


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "organization_type",
        "verification_status",
        "created_by",
        "created_at",
        "updated_at",
    )

    list_filter = (
        "organization_type",
        "verification_status",
        "created_at",
    )

    search_fields = (
        "name",
        "slug",
        "description",
        "created_by__username",
        "created_by__email",
    )

    list_select_related = ("created_by",)

    readonly_fields = (
        "name",
        "slug",
        "organization_type",
        "description",
        "website",
        "location",
        "verification_status",
        "created_at",
        "updated_at",
        "created_by",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Membership)
class MembershipAdmin(admin.ModelAdmin):
    list_display = (
        "organization",
        "user",
        "role",
        "status",
        "joined_at",
        "removed_at",
        "removed_by",
    )

    list_filter = (
        "role",
        "status",
        "created_at",
    )

    search_fields = (
        "organization__name",
        "user__username",
        "user__email",
        "removed_by__username",
    )

    list_select_related = (
        "organization",
        "user",
        "removed_by",
    )

    readonly_fields = (
        "organization",
        "user",
        "role",
        "status",
        "joined_at",
        "removed_at",
        "removed_by",
        "created_at",
        "updated_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(OrganizationVerificationEvent)
class OrganizationVerificationEventAdmin(admin.ModelAdmin):
    list_display = (
        "organization",
        "previous_status",
        "new_status",
        "actor",
        "created_at",
    )

    list_filter = (
        "previous_status",
        "new_status",
        "created_at",
    )

    search_fields = (
        "organization__name",
        "actor__username",
        "actor__email",
        "notes",
    )

    list_select_related = (
        "organization",
        "actor",
    )

    readonly_fields = (
        "organization",
        "previous_status",
        "new_status",
        "actor",
        "notes",
        "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
