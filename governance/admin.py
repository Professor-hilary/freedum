
from django.contrib import admin

from .models import (
    ConflictOfInterest,
    GovernanceAssignment,
    GovernanceAuditEvent,
    GovernanceDecision,
    GovernancePolicy,
    GovernancePolicyVersion,
)


class GovernanceReadOnlyAdmin(admin.ModelAdmin):
    def has_module_permission(self, request):
        return request.user.is_superuser or self.has_view_permission(
            request
        )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(GovernancePolicy)
class GovernancePolicyAdmin(GovernanceReadOnlyAdmin):
    list_display = (
        "title",
        "policy_type",
        "scope",
        "created_by",
        "created_at",
    )
    list_filter = ("policy_type", "scope")
    search_fields = ("title", "slug", "description")
    ordering = ("title",)

    def has_view_permission(self, request, obj=None):
        return (
            request.user.is_superuser
            or request.user.governance_assignments.filter(
                revoked_at__isnull=True,
                role__in=[
                    "governance_administrator",
                    "policy_author",
                    "policy_reviewer",
                    "policy_approver",
                    "policy_adopter",
                    "governance_auditor",
                ],
            ).exists()
        )


@admin.register(GovernancePolicyVersion)
class GovernancePolicyVersionAdmin(GovernanceReadOnlyAdmin):
    list_display = (
        "policy",
        "version_number",
        "status",
        "authored_by",
        "created_at",
    )
    list_filter = ("status",)
    search_fields = ("policy__title", "title", "content")
    ordering = ("policy", "-version_number")

    def has_view_permission(self, request, obj=None):
        return GovernancePolicyAdmin.has_view_permission(
            self, request, obj
        )


@admin.register(GovernanceAssignment)
class GovernanceAssignmentAdmin(GovernanceReadOnlyAdmin):
    list_display = (
        "user",
        "role",
        "assigned_by",
        "assigned_at",
        "revoked_at",
    )
    list_filter = ("role", "revoked_at")
    search_fields = ("user__username", "user__email")

    def has_view_permission(self, request, obj=None):
        return (
            request.user.is_superuser
            or request.user.governance_assignments.filter(
                role="governance_administrator",
                revoked_at__isnull=True,
            ).exists()
        )


@admin.register(GovernanceDecision)
class GovernanceDecisionAdmin(GovernanceReadOnlyAdmin):
    list_display = (
        "reference",
        "decision_type",
        "outcome",
        "decided_by",
        "decided_at",
    )
    list_filter = ("decision_type", "outcome")
    search_fields = ("reference", "rationale")

    def has_view_permission(self, request, obj=None):
        return GovernancePolicyAdmin.has_view_permission(
            self, request, obj
        )


@admin.register(ConflictOfInterest)
class ConflictOfInterestAdmin(GovernanceReadOnlyAdmin):
    list_display = (
        "id",
        "declarant",
        "status",
        "assessed_by",
        "created_at",
    )
    list_filter = ("status",)
    search_fields = (
        "declarant__username",
        "description",
        "affected_parties",
    )

    def has_view_permission(self, request, obj=None):
        return (
            request.user.is_superuser
            or request.user.governance_assignments.filter(
                revoked_at__isnull=True,
                role__in=[
                    "governance_administrator",
                    "conflict_officer",
                    "governance_auditor",
                ],
            ).exists()
        )


@admin.register(GovernanceAuditEvent)
class GovernanceAuditEventAdmin(GovernanceReadOnlyAdmin):
    list_display = (
        "event_type",
        "actor",
        "policy",
        "policy_version",
        "created_at",
    )
    list_filter = ("event_type",)
    search_fields = ("description", "actor__username")
    ordering = ("-created_at",)

    def has_view_permission(self, request, obj=None):
        return (
            request.user.is_superuser
            or request.user.governance_assignments.filter(
                revoked_at__isnull=True,
                role__in=[
                    "governance_administrator",
                    "governance_auditor",
                ],
            ).exists()
        )
