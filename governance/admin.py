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
    """
    Governance records are managed through the institutional interface
    and governance services, not through Django's generic admin.
    """

    view_roles = ()

    def has_view_permission(self, request, obj=None):
        if not request.user.is_authenticated:
            return False

        return request.user.governance_assignments.filter(
            revoked_at__isnull=True,
            role__in=self.view_roles,
        ).exists()

    def has_module_permission(self, request):
        return self.has_view_permission(request)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(GovernancePolicy)
class GovernancePolicyAdmin(GovernanceReadOnlyAdmin):
    view_roles = (
        "governance_administrator",
        "policy_author",
        "policy_reviewer",
        "policy_approver",
        "policy_adopter",
        "governance_auditor",
    )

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


@admin.register(GovernancePolicyVersion)
class GovernancePolicyVersionAdmin(GovernanceReadOnlyAdmin):
    view_roles = GovernancePolicyAdmin.view_roles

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


@admin.register(GovernanceAssignment)
class GovernanceAssignmentAdmin(GovernanceReadOnlyAdmin):
    view_roles = ("governance_administrator",)

    list_display = (
        "user",
        "role",
        "assigned_by",
        "assigned_at",
        "revoked_at",
    )
    list_filter = ("role", "revoked_at")
    search_fields = ("user__username", "user__email")


@admin.register(GovernanceDecision)
class GovernanceDecisionAdmin(GovernanceReadOnlyAdmin):
    view_roles = GovernancePolicyAdmin.view_roles

    list_display = (
        "reference",
        "decision_type",
        "outcome",
        "decided_by",
        "decided_at",
    )
    list_filter = ("decision_type", "outcome")
    search_fields = ("reference", "rationale")


@admin.register(ConflictOfInterest)
class ConflictOfInterestAdmin(GovernanceReadOnlyAdmin):
    view_roles = (
        "governance_administrator",
        "conflict_officer",
        "governance_auditor",
    )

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


@admin.register(GovernanceAuditEvent)
class GovernanceAuditEventAdmin(GovernanceReadOnlyAdmin):
    view_roles = (
        "governance_administrator",
        "governance_auditor",
    )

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
