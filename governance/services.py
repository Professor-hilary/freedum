import uuid

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import (
    ConflictOfInterest,
    GovernanceAssignment,
    GovernanceAuditEvent,
    GovernanceDecision,
    GovernancePolicy,
    GovernancePolicyVersion,
    PolicyType,
    Scope,
)


User = get_user_model()


# ---------------------------------------------------------------------
# Shared authorization and audit helpers
# ---------------------------------------------------------------------


def _require_actor(actor):
    if actor is None or not actor.is_authenticated:
        raise PermissionDenied("Authentication is required.")
    return actor


def _has_role(actor, role):
    return GovernanceAssignment.objects.filter(
        user=actor,
        role=role,
        revoked_at__isnull=True,
    ).exists()


def has_active_governance_role(actor, role):
    """
    Return whether an active user holds the requested
    institutional governance appointment.
    """
    if actor is None or not actor.is_authenticated or not actor.is_active:
        return False

    return _has_role(actor, role)


def _require_role(actor, *roles):
    _require_actor(actor)

    if not _has_any_role(actor, *roles):
        raise PermissionDenied("You do not have the required governance authority.")


def _has_any_role(actor, *roles):
    return GovernanceAssignment.objects.filter(
        user=actor,
        role__in=roles,
        revoked_at__isnull=True,
    ).exists()


def _record_audit(
    *,
    actor,
    event_type,
    description,
    policy=None,
    policy_version=None,
    decision=None,
    assignment=None,
    conflict=None,
    metadata=None,
):
    return GovernanceAuditEvent.objects.create(
        actor=actor,
        event_type=event_type,
        description=description,
        policy=policy,
        policy_version=policy_version,
        decision=decision,
        assignment=assignment,
        conflict=conflict,
        metadata=metadata or {},
    )


def _lock_policy(policy_id):
    try:
        return GovernancePolicy.objects.select_for_update().get(pk=policy_id)
    except GovernancePolicy.DoesNotExist:
        raise ValidationError("The requested policy does not exist.")


def _lock_version(version_id):
    try:
        policy_id = GovernancePolicyVersion.objects.values_list(
            "policy_id",
            flat=True,
        ).get(pk=version_id)
    except GovernancePolicyVersion.DoesNotExist:
        raise ValidationError("The requested policy version does not exist.")

    # All policy-version operations acquire locks in this order:
    # parent policy first, then the individual version.
    policy = _lock_policy(policy_id)

    try:
        version = GovernancePolicyVersion.objects.select_for_update(of=("self",)).get(
            pk=version_id, policy_id=policy.pk
        )
    except GovernancePolicyVersion.DoesNotExist:
        raise ValidationError("The requested policy version does not exist.")

    return version, policy


def _new_decision_reference():
    return f"GOV-{uuid.uuid4().hex[:20].upper()}"


def _create_decision(
    *,
    actor,
    decision_type,
    outcome,
    rationale,
    policy_version=None,
):
    if not rationale or not rationale.strip():
        raise ValidationError("A decision rationale is required.")

    return GovernanceDecision.objects.create(
        policy_version=policy_version,
        decision_type=decision_type,
        outcome=outcome,
        decided_by=actor,
        rationale=rationale.strip(),
        reference=_new_decision_reference(),
    )


def _require_no_recusal(actor, version):
    """
    Prevent an actor from deciding a policy version where
    an unresolved declaration requires their recusal.
    """
    related_decision_ids = GovernanceDecision.objects.filter(
        policy_version=version,
    ).values_list("pk", flat=True)

    conflict_exists = (
        ConflictOfInterest.objects.filter(
            declarant=actor,
            status=ConflictOfInterest.Status.RECUSAL_REQUIRED,
        )
        .filter(
            Q(related_policy_version=version)
            | Q(related_decision_id__in=related_decision_ids)
        )
        .exists()
    )

    if conflict_exists:
        raise PermissionDenied(
            "You are recused from decisions concerning this policy version."
        )


# ---------------------------------------------------------------------
# Institutional appointments
# ---------------------------------------------------------------------


@transaction.atomic
def assign_governance_role(
    *,
    actor,
    user,
    role,
):
    _require_actor(actor)

    valid_roles = {value for value, _ in GovernanceAssignment.Role.choices}

    if role not in valid_roles:
        raise ValidationError("Invalid governance role.")

    if user is None or not user.is_active:
        raise ValidationError("The appointed account must be active.")

    _require_role(
        actor,
        GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR,
    )

    if actor.pk == user.pk:
        raise ValidationError("You cannot appoint yourself to a governance role.")

    if GovernanceAssignment.objects.filter(
        user=user,
        role=role,
        revoked_at__isnull=True,
    ).exists():
        raise ValidationError(
            "The user already holds this active governance appointment."
        )

    assignment = GovernanceAssignment.objects.create(
        user=user,
        role=role,
        assigned_by=actor,
    )

    _record_audit(
        actor=actor,
        event_type=GovernanceAuditEvent.EventType.ASSIGNMENT_CREATED,
        description=(f"{actor} appointed {user} as {assignment.get_role_display()}."),
        assignment=assignment,
        metadata={
            "role": role,
            "appointed_user_id": user.pk,
        },
    )

    return assignment


@transaction.atomic
def revoke_governance_role(
    *,
    actor,
    assignment_id,
    reason,
):
    _require_actor(actor)

    if not reason or not reason.strip():
        raise ValidationError("A revocation reason is required.")

    try:
        assignment = GovernanceAssignment.objects.select_for_update().get(
            pk=assignment_id
        )
    except GovernanceAssignment.DoesNotExist:
        raise ValidationError("The appointment does not exist.")

    if assignment.revoked_at is not None:
        raise ValidationError("This appointment has already been revoked.")

    if assignment.user_id == actor.pk:
        raise ValidationError("You cannot revoke your own appointment.")

    # if assignment.role == GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR:
    #     if not actor.is_superuser:
    #         raise PermissionDenied(
    #             "Only a superuser may revoke a governance administrator."
    #         )
    # else:
    #     _require_role(
    #         actor,
    #         GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR,
    #     )

    _require_role(
        actor,
        GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR,
    )

    if assignment.role == GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR:
        active_administrators = list(
            GovernanceAssignment.objects.select_for_update().filter(
                role=GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR,
                revoked_at__isnull=True,
            )
        )

        if len(active_administrators) <= 1:
            raise ValidationError(
                "The last governance administrator cannot be removed. "
                "Appoint a replacement first."
            )

    assignment.revoked_at = timezone.now()
    assignment.revoked_by = actor
    assignment.save(update_fields=["revoked_at", "revoked_by"])

    _record_audit(
        actor=actor,
        event_type=GovernanceAuditEvent.EventType.ASSIGNMENT_REVOKED,
        description=(
            f"{actor} revoked {assignment.user}'s "
            f"{assignment.get_role_display()} appointment: {reason.strip()}"
        ),
        assignment=assignment,
        metadata={"reason": reason.strip()},
    )

    return assignment


# ---------------------------------------------------------------------
# Policy creation and versioning
# ---------------------------------------------------------------------


@transaction.atomic
def create_policy(
    *,
    actor,
    title,
    slug,
    policy_type=PolicyType.OTHER,
    scope=Scope.PLATFORM,
    description="",
    initial_content,
    division=None,
    organization=None,
):
    _require_role(
        actor,
        GovernanceAssignment.Role.POLICY_AUTHOR,
        GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR,
    )

    if not title or not title.strip():
        raise ValidationError("A policy title is required.")

    if not initial_content or not initial_content.strip():
        raise ValidationError("Initial policy content is required.")

    policy = GovernancePolicy(
        title=title.strip(),
        slug=slug,
        policy_type=policy_type,
        scope=scope,
        description=description,
        division=division,
        organization=organization,
        created_by=actor,
    )

    policy.full_clean()
    policy.save()

    version = GovernancePolicyVersion.objects.create(
        policy=policy,
        version_number=1,
        title=title.strip(),
        content=initial_content,
        authored_by=actor,
    )

    _record_audit(
        actor=actor,
        event_type=GovernanceAuditEvent.EventType.POLICY_CREATED,
        description=f"Created governance policy: {policy.title}.",
        policy=policy,
        metadata={"slug": policy.slug},
    )

    _record_audit(
        actor=actor,
        event_type=GovernanceAuditEvent.EventType.VERSION_CREATED,
        description=f"Created initial version of {policy.title}.",
        policy=policy,
        policy_version=version,
        metadata={"version_number": 1},
    )

    return policy


@transaction.atomic
def create_policy_version(
    *,
    actor,
    policy_id,
    title,
    content,
    change_summary,
):
    _require_role(
        actor,
        GovernanceAssignment.Role.POLICY_AUTHOR,
        GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR,
    )

    policy = _lock_policy(policy_id)

    if not title or not title.strip():
        raise ValidationError("A version title is required.")

    if not content or not content.strip():
        raise ValidationError("Policy content is required.")

    latest = (
        GovernancePolicyVersion.objects.filter(policy=policy)
        .order_by("-version_number")
        .first()
    )

    version_number = latest.version_number + 1 if latest else 1

    version = GovernancePolicyVersion.objects.create(
        policy=policy,
        version_number=version_number,
        title=title.strip(),
        content=content,
        change_summary=change_summary,
        authored_by=actor,
    )

    _record_audit(
        actor=actor,
        event_type=GovernanceAuditEvent.EventType.VERSION_CREATED,
        description=(f"Created version {version_number} of {policy.title}."),
        policy=policy,
        policy_version=version,
        metadata={"version_number": version_number},
    )

    return version


@transaction.atomic
def update_draft_policy_version(
    *,
    actor,
    version_id,
    title,
    content,
    change_summary="",
):
    _require_actor(actor)

    version, policy = _lock_version(version_id)

    if version.status != GovernancePolicyVersion.Status.DRAFT:
        raise ValidationError("Only draft policy versions may be edited.")

    if version.authored_by_id != actor.pk and not _has_role(
        actor,
        GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR,
    ):
        raise PermissionDenied("You cannot edit another person's policy draft.")

    if not title or not title.strip():
        raise ValidationError("A version title is required.")

    if not content or not content.strip():
        raise ValidationError("Policy content is required.")

    version.title = title.strip()
    version.content = content
    version.change_summary = change_summary
    version.save(
        update_fields=[
            "title",
            "content",
            "change_summary",
            "updated_at",
        ]
    )

    _record_audit(
        actor=actor,
        event_type=GovernanceAuditEvent.EventType.OTHER,
        description=f"Updated draft version {version.version_number}.",
        policy=policy,
        policy_version=version,
    )

    return version


# ---------------------------------------------------------------------
# Policy review and approval
# ---------------------------------------------------------------------


@transaction.atomic
def submit_policy_version(
    *,
    actor,
    version_id,
):
    _require_actor(actor)

    version, policy = _lock_version(version_id)

    if version.status != GovernancePolicyVersion.Status.DRAFT:
        raise ValidationError("Only draft versions can be submitted.")

    if version.authored_by_id != actor.pk and not _has_role(
        actor,
        GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR,
    ):
        raise PermissionDenied("You cannot edit another person's policy draft.")

    version.status = GovernancePolicyVersion.Status.UNDER_REVIEW
    version.submitted_at = timezone.now()
    version.save(update_fields=["status", "submitted_at", "updated_at"])

    _record_audit(
        actor=actor,
        event_type=GovernanceAuditEvent.EventType.VERSION_SUBMITTED,
        description=(
            f"Submitted {policy.title} version " f"{version.version_number} for review."
        ),
        policy=policy,
        policy_version=version,
    )

    return version


@transaction.atomic
def record_policy_review(
    *,
    actor,
    version_id,
    rationale,
    defer=False,
):
    _require_role(
        actor,
        GovernanceAssignment.Role.POLICY_REVIEWER,
        GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR,
    )

    version, policy = _lock_version(version_id)

    if version.status != GovernancePolicyVersion.Status.UNDER_REVIEW:
        raise ValidationError("Only submitted policy versions can be reviewed.")

    if version.authored_by_id == actor.pk:
        raise PermissionDenied("Authors cannot independently review their own policy.")

    _require_no_recusal(actor, version)

    decision = _create_decision(
        actor=actor,
        decision_type=GovernanceDecision.DecisionType.POLICY_REVIEW,
        outcome=(
            GovernanceDecision.Outcome.DEFERRED
            if defer
            else GovernanceDecision.Outcome.NOTED
        ),
        rationale=rationale,
        policy_version=version,
    )

    if defer:
        version.status = GovernancePolicyVersion.Status.REVISION_REQUESTED
        version.save(update_fields=["status", "updated_at"])

    # if defer:
    #     version.status = GovernancePolicyVersion.Status.DRAFT
    #     version.submitted_at = None
    #     version.save(update_fields=["status", "submitted_at", "updated_at"])

    _record_audit(
        actor=actor,
        event_type=GovernanceAuditEvent.EventType.OTHER,
        description=(
            f"Recorded a review of {policy.title} " f"version {version.version_number}."
        ),
        policy=policy,
        policy_version=version,
        decision=decision,
        metadata={"deferred": defer},
    )

    return decision


@transaction.atomic
def decide_policy_version(
    *,
    actor,
    version_id,
    approved,
    rationale,
):
    _require_role(
        actor,
        GovernanceAssignment.Role.POLICY_APPROVER,
        GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR,
    )

    version, policy = _lock_version(version_id)

    if version.status != GovernancePolicyVersion.Status.UNDER_REVIEW:
        raise ValidationError(
            "Only versions under review can receive an approval decision."
        )

    if version.authored_by_id == actor.pk:
        raise PermissionDenied("An author cannot approve or reject their own policy.")

    _require_no_recusal(actor, version)

    outcome = (
        GovernanceDecision.Outcome.APPROVED
        if approved
        else GovernanceDecision.Outcome.REJECTED
    )

    decision_type = (
        GovernanceDecision.DecisionType.POLICY_APPROVAL
        if approved
        else GovernanceDecision.DecisionType.POLICY_REJECTION
    )

    decision = _create_decision(
        actor=actor,
        decision_type=decision_type,
        outcome=outcome,
        rationale=rationale,
        policy_version=version,
    )

    if approved:
        version.status = GovernancePolicyVersion.Status.APPROVED
        version.approved_at = timezone.now()

        version.save(update_fields=["status", "approved_at", "updated_at"])

        event_type = GovernanceAuditEvent.EventType.VERSION_APPROVED
    else:
        version.status = GovernancePolicyVersion.Status.REJECTED
        version.save(update_fields=["status", "updated_at"])

        event_type = GovernanceAuditEvent.EventType.VERSION_REJECTED

    if version.submitted_at is None:
        raise ValidationError(
            "The submitted version has no valid submission timestamp."
        )

    has_independent_review = (
        GovernanceDecision.objects.filter(
            policy_version=version,
            decision_type=GovernanceDecision.DecisionType.POLICY_REVIEW,
            outcome=GovernanceDecision.Outcome.NOTED,
            created_at__gte=version.submitted_at,
        )
        .exclude(
            decided_by=actor,
        )
        .exists()
    )

    if not has_independent_review:
        raise ValidationError(
            "An independent policy review is required before approval."
        )

    _record_audit(
        actor=actor,
        event_type=event_type,
        description=(
            f"{'Approved' if approved else 'Rejected'} "
            f"{policy.title} version {version.version_number}."
        ),
        policy=policy,
        policy_version=version,
        decision=decision,
    )

    return decision


# ---------------------------------------------------------------------
# Policy adoption and retirement
# ---------------------------------------------------------------------


@transaction.atomic
def adopt_policy_version(
    *,
    actor,
    version_id,
    rationale,
):
    _require_role(
        actor,
        GovernanceAssignment.Role.POLICY_ADOPTER,
        GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR,
    )

    version, policy = _lock_version(version_id)

    if version.status != GovernancePolicyVersion.Status.APPROVED:
        raise ValidationError("Only approved policy versions can be adopted.")

    if version.authored_by_id == actor.pk:
        raise PermissionDenied("An author cannot adopt their own policy version.")

    previous_approval = GovernanceDecision.objects.filter(
        policy_version=version,
        decision_type=GovernanceDecision.DecisionType.POLICY_APPROVAL,
        outcome=GovernanceDecision.Outcome.APPROVED,
    ).first()

    if previous_approval is None:
        raise ValidationError("A formal approval decision is required before adoption.")

    if previous_approval.decided_by_id == actor.pk:
        raise PermissionDenied(
            "The approver cannot independently adopt the same version."
        )

    _require_no_recusal(actor, version)

    now = timezone.now()

    previous_active = (
        GovernancePolicyVersion.objects.select_for_update()
        .filter(
            policy=policy,
            status=GovernancePolicyVersion.Status.ACTIVE,
        )
        .exclude(pk=version.pk)
        .first()
    )

    if previous_active:
        previous_active.status = GovernancePolicyVersion.Status.SUPERSEDED
        previous_active.superseded_at = now
        previous_active.save(
            update_fields=[
                "status",
                "superseded_at",
                "updated_at",
            ]
        )

        _record_audit(
            actor=actor,
            event_type=GovernanceAuditEvent.EventType.VERSION_SUPERSEDED,
            description=(
                f"Superseded {policy.title} version "
                f"{previous_active.version_number}."
            ),
            policy=policy,
            policy_version=previous_active,
        )

    decision = _create_decision(
        actor=actor,
        decision_type=GovernanceDecision.DecisionType.POLICY_ADOPTION,
        outcome=GovernanceDecision.Outcome.ADOPTED,
        rationale=rationale,
        policy_version=version,
    )

    version.status = GovernancePolicyVersion.Status.ACTIVE
    version.adopted_at = now
    version.effective_at = now

    version.save(
        update_fields=[
            "status",
            "adopted_at",
            "effective_at",
            "updated_at",
        ]
    )

    _record_audit(
        actor=actor,
        event_type=GovernanceAuditEvent.EventType.VERSION_ADOPTED,
        description=(f"Adopted {policy.title} version {version.version_number}."),
        policy=policy,
        policy_version=version,
        decision=decision,
    )

    return version


@transaction.atomic
def retire_policy(
    *,
    actor,
    policy_id,
    rationale,
):
    _require_role(
        actor,
        GovernanceAssignment.Role.POLICY_ADOPTER,
        GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR,
    )

    policy = _lock_policy(policy_id)

    version = (
        GovernancePolicyVersion.objects.select_for_update()
        .filter(
            policy=policy,
            status=GovernancePolicyVersion.Status.ACTIVE,
        )
        .first()
    )

    if version is None:
        raise ValidationError("This policy has no active version.")

    previous_adoption = GovernanceDecision.objects.filter(
        policy_version=version,
        decision_type=GovernanceDecision.DecisionType.POLICY_ADOPTION,
        outcome=GovernanceDecision.Outcome.ADOPTED,
    ).first()

    if previous_adoption and previous_adoption.decided_by_id == actor.pk:
        raise PermissionDenied(
            "The adopter cannot independently retire the same version."
        )

    _require_no_recusal(actor, version)

    decision = _create_decision(
        actor=actor,
        decision_type=GovernanceDecision.DecisionType.POLICY_RETIREMENT,
        outcome=GovernanceDecision.Outcome.RETIRED,
        rationale=rationale,
        policy_version=version,
    )

    version.status = GovernancePolicyVersion.Status.RETIRED
    version.retired_at = timezone.now()
    version.save(update_fields=["status", "retired_at", "updated_at"])

    _record_audit(
        actor=actor,
        event_type=GovernanceAuditEvent.EventType.VERSION_RETIRED,
        description=f"Retired {policy.title} version {version.version_number}.",
        policy=policy,
        policy_version=version,
        decision=decision,
    )

    return version


# ---------------------------------------------------------------------
# Conflicts of interest
# ---------------------------------------------------------------------


@transaction.atomic
def declare_conflict(
    *,
    actor,
    description,
    related_policy_version=None,
    related_decision=None,
    affected_parties="",
):
    _require_actor(actor)

    if not description or not description.strip():
        raise ValidationError("A conflict description is required.")

    if related_policy_version is not None and related_policy_version.pk is None:
        raise ValidationError("The related policy version must be saved.")

    if related_decision is not None:
        if related_decision.pk is None:
            raise ValidationError("The related decision must be saved.")

        if related_policy_version is None:
            related_policy_version = (
                GovernancePolicyVersion.objects.get(
                    pk=related_decision.policy_version_id
                )
                if related_decision.policy_version_id
                else None
            )
        elif related_decision.policy_version_id != related_policy_version.pk:
            raise ValidationError(
                "The decision and policy version must refer to the same version."
            )

    conflict = ConflictOfInterest.objects.create(
        declarant=actor,
        description=description.strip(),
        related_policy_version=related_policy_version,
        related_decision=related_decision,
        affected_parties=affected_parties,
    )

    _record_audit(
        actor=actor,
        event_type=GovernanceAuditEvent.EventType.CONFLICT_DECLARED,
        description=f"{actor} declared a conflict of interest.",
        policy_version=related_policy_version,
        decision=related_decision,
        conflict=conflict,
    )

    return conflict


@transaction.atomic
def assess_conflict(
    *,
    actor,
    conflict_id,
    status,
    mitigation_notes="",
):
    _require_role(
        actor,
        GovernanceAssignment.Role.CONFLICT_OFFICER,
        GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR,
    )

    valid_statuses = {
        ConflictOfInterest.Status.ACCEPTED,
        ConflictOfInterest.Status.MITIGATION_REQUIRED,
        ConflictOfInterest.Status.RECUSAL_REQUIRED,
    }

    if status not in valid_statuses:
        raise ValidationError("Invalid conflict assessment outcome.")

    try:
        conflict = ConflictOfInterest.objects.select_for_update().get(pk=conflict_id)
    except ConflictOfInterest.DoesNotExist:
        raise ValidationError("The conflict declaration does not exist.")

    if conflict.declarant_id == actor.pk:
        raise PermissionDenied("You cannot assess your own conflict declaration.")

    if conflict.status in {
        ConflictOfInterest.Status.RESOLVED,
        ConflictOfInterest.Status.DISMISSED,
    }:
        raise ValidationError("This conflict has already been closed.")

    if conflict.assessed_at is not None:
        raise ValidationError("This declaration has already been assessed.")

    now = timezone.now()

    conflict.status = status
    conflict.assessed_by = actor
    conflict.assessed_at = now
    conflict.mitigation_notes = mitigation_notes

    conflict.save(
        update_fields=[
            "status",
            "assessed_by",
            "assessed_at",
            "mitigation_notes",
            "updated_at",
        ]
    )

    _record_audit(
        actor=actor,
        event_type=GovernanceAuditEvent.EventType.CONFLICT_ASSESSED,
        description=(f"Assessed conflict declaration #{conflict.pk}: {status}."),
        policy_version=conflict.related_policy_version,
        decision=conflict.related_decision,
        conflict=conflict,
        metadata={
            "status": status,
            "mitigation_notes": mitigation_notes,
        },
    )

    return conflict


@transaction.atomic
def resolve_conflict(
    *,
    actor,
    conflict_id,
    resolution_notes,
    dismissed=False,
):
    _require_role(
        actor,
        GovernanceAssignment.Role.CONFLICT_OFFICER,
        GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR,
    )

    try:
        conflict = ConflictOfInterest.objects.select_for_update().get(pk=conflict_id)
    except ConflictOfInterest.DoesNotExist:
        raise ValidationError("The conflict declaration does not exist.")

    if conflict.declarant_id == actor.pk:
        raise PermissionDenied("You cannot resolve your own conflict declaration.")

    if conflict.status in {
        ConflictOfInterest.Status.RESOLVED,
        ConflictOfInterest.Status.DISMISSED,
    }:
        raise ValidationError("This conflict has already been closed.")

    if conflict.assessed_at is None:
        raise ValidationError("A conflict must be assessed before it can be resolved.")

    if not resolution_notes or not resolution_notes.strip():
        raise ValidationError("Resolution notes are required.")

    now = timezone.now()

    conflict.status = (
        ConflictOfInterest.Status.DISMISSED
        if dismissed
        else ConflictOfInterest.Status.RESOLVED
    )
    conflict.resolved_by = actor
    conflict.resolved_at = now
    conflict.mitigation_notes = (
        f"{conflict.mitigation_notes}\n\n" f"Resolution: {resolution_notes.strip()}"
    ).strip()

    conflict.save(
        update_fields=[
            "status",
            "resolved_by",
            "resolved_at",
            "mitigation_notes",
            "updated_at",
        ]
    )

    _record_audit(
        actor=actor,
        event_type=GovernanceAuditEvent.EventType.CONFLICT_RESOLVED,
        description=(
            f"{'Dismissed' if dismissed else 'Resolved'} "
            f"conflict declaration #{conflict.pk}."
        ),
        policy_version=conflict.related_policy_version,
        decision=conflict.related_decision,
        conflict=conflict,
        metadata={
            "dismissed": dismissed,
            "resolution": resolution_notes.strip(),
        },
    )

    return conflict
