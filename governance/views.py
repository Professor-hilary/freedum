from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from organizations.models import Organization
from organizations.services import decide_organization_verification
from .forms import GovernanceAppointmentForm, GovernanceRevocationForm
from .models import (
    ConflictOfInterest,
    GovernanceAssignment,
    GovernanceAuditEvent,
    GovernancePolicy,
)
from .services import assign_governance_role, revoke_governance_role


GOVERNANCE_ADMIN = GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR
GOVERNANCE_AUDITOR = GovernanceAssignment.Role.GOVERNANCE_AUDITOR

GOVERNANCE_ROLES = [role for role, _label in GovernanceAssignment.Role.choices]


def _has_governance_role(user, *roles):
    if not user or not user.is_authenticated or not user.is_active:
        return False

    return GovernanceAssignment.objects.filter(
        user=user,
        user__is_active=True,
        role__in=roles,
        revoked_at__isnull=True,
    ).exists()


def _require_governance_role(user, *roles):
    if not _has_governance_role(user, *roles):
        raise PermissionDenied(
            "You do not have the required institutional governance authority."
        )


@login_required
def dashboard(request):
    _require_governance_role(request.user, *GOVERNANCE_ROLES)

    active_assignments = GovernanceAssignment.objects.filter(
        revoked_at__isnull=True
    ).select_related("user", "assigned_by")

    recent_events = GovernanceAuditEvent.objects.select_related(
        "actor",
        "assignment",
        "policy",
        "policy_version",
        "decision",
        "conflict",
    )[:10]

    context = {
        "active_assignment_count": active_assignments.count(),
        "policy_count": GovernancePolicy.objects.count(),
        "conflict_count": ConflictOfInterest.objects.count(),
        "audit_event_count": GovernanceAuditEvent.objects.count(),
        "active_assignments": active_assignments[:10],
        "recent_events": recent_events,
        "can_manage_appointments": _has_governance_role(request.user, GOVERNANCE_ADMIN),
        "can_view_audit": _has_governance_role(
            request.user, GOVERNANCE_ADMIN, GOVERNANCE_AUDITOR
        ),
    }

    return render(request, "governance/dashboard.html", context)


@login_required
def appointments(request):
    _require_governance_role(request.user, GOVERNANCE_ADMIN)

    form = GovernanceAppointmentForm(request.POST or None)

    if request.method == "POST" and form.is_valid():
        try:
            assign_governance_role(
                actor=request.user,
                user=form.cleaned_data["user"],
                role=form.cleaned_data["role"],
            )
        except (PermissionDenied, ValidationError) as exc:
            form.add_error(None, str(exc))
        else:
            messages.success(
                request,
                "The institutional appointment was recorded.",
            )
            return redirect("governance:appointments")

    active_assignments = GovernanceAssignment.objects.filter(
        revoked_at__isnull=True
    ).select_related("user", "assigned_by")

    revoked_assignments = GovernanceAssignment.objects.filter(
        revoked_at__isnull=False
    ).select_related("user", "assigned_by", "revoked_by")

    return render(
        request,
        "governance/appointments.html",
        {
            "form": form,
            "revocation_form": GovernanceRevocationForm(),
            "active_assignments": active_assignments,
            "revoked_assignments": revoked_assignments[:50],
        },
    )


@login_required
@require_POST
def revoke_appointment(request, assignment_id):
    _require_governance_role(request.user, GOVERNANCE_ADMIN)

    assignment = get_object_or_404(
        GovernanceAssignment,
        pk=assignment_id,
        revoked_at__isnull=True,
    )

    form = GovernanceRevocationForm(request.POST)

    if form.is_valid():
        try:
            revoke_governance_role(
                actor=request.user,
                assignment_id=assignment.pk,
                reason=form.cleaned_data["reason"],
            )
        except (PermissionDenied, ValidationError) as exc:
            messages.error(request, str(exc))
        else:
            messages.success(
                request,
                f"The appointment held by {assignment.user} was revoked.",
            )
    else:
        messages.error(
            request,
            "A valid revocation reason of at least 10 characters is required.",
        )

    return redirect("governance:appointments")


@login_required
def audit_register(request):
    _require_governance_role(
        request.user,
        GOVERNANCE_ADMIN,
        GOVERNANCE_AUDITOR,
    )

    events = GovernanceAuditEvent.objects.select_related(
        "actor",
        "policy",
        "policy_version",
        "decision",
        "assignment",
        "conflict",
    )

    event_type = request.GET.get("event_type", "").strip()
    if event_type:
        valid_types = {
            value for value, _label in GovernanceAuditEvent.EventType.choices
        }
        if event_type in valid_types:
            events = events.filter(event_type=event_type)

    return render(
        request,
        "governance/audit_register.html",
        {
            "events": events[:200],
            "event_types": GovernanceAuditEvent.EventType.choices,
            "selected_event_type": event_type,
        },
    )


@login_required
def organization_verification_queue(request):
    _require_governance_role(request.user, GOVERNANCE_ADMIN)

    pending_organizations = (
        Organization.objects.filter(
            verification_status=Organization.VerificationStatus.PENDING,
        )
        .select_related("created_by")
        .prefetch_related(
            "verification_events__actor",
        )
    )

    return render(
        request,
        "governance/organization_verification.html",
        {
            "organizations": pending_organizations,
            "pending_count": pending_organizations.count(),
        },
    )


@login_required
@require_POST
def decide_organization_verification_view(request, organization_id):
    _require_governance_role(request.user, GOVERNANCE_ADMIN)

    organization = get_object_or_404(
        Organization,
        pk=organization_id,
        verification_status=Organization.VerificationStatus.PENDING,
    )

    decision = request.POST.get("decision", "").strip()
    notes = request.POST.get("notes", "").strip()

    try:
        decide_organization_verification(
            organization=organization,
            actor=request.user,
            decision=decision,
            notes=notes,
        )
    except (PermissionError, ValueError) as exc:
        messages.error(request, str(exc))
    else:
        if decision == Organization.VerificationStatus.VERIFIED:
            messages.success(
                request,
                f"{organization.name} has been verified.",
            )
        else:
            messages.success(
                request,
                f"{organization.name}'s verification request was rejected.",
            )

    return redirect("governance:organization_verification")
