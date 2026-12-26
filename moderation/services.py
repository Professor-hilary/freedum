import uuid

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from community.models import Comment
from organizations.models import Membership, Organization
from portfolio.models import Project, ProjectMembership
from profiles.models import Profile
from publishing.models import Article

from .models import (
    ModerationAction,
    ModerationActionReversal,
    ModerationAppeal,
    ModerationAssignment,
    ModerationAuditEvent,
    ModerationCase,
    ModerationEvidence,
    ModerationReport,
)


User = get_user_model()


# ---------------------------------------------------------------------
# Authentication and authority
# ---------------------------------------------------------------------


def _require_active_user(actor):
    if not actor or not actor.is_authenticated or not actor.is_active:
        raise PermissionDenied("An active authenticated account is required.")

    return actor


def _require_moderation_role(actor, role):
    _require_active_user(actor)

    has_role = ModerationAssignment.objects.filter(
        user=actor,
        role=role,
        revoked_at__isnull=True,
    ).exists()

    if not has_role:
        raise PermissionDenied(f"An active {role} assignment is required.")


# ---------------------------------------------------------------------
# Audit history
# ---------------------------------------------------------------------


def _record_audit_event(
    *,
    actor,
    event_type,
    description,
    case=None,
    metadata=None,
):
    return ModerationAuditEvent.objects.create(
        case=case,
        actor=actor,
        event_type=event_type,
        description=description,
        metadata=metadata or {},
    )


# ---------------------------------------------------------------------
# Moderator appointments
# ---------------------------------------------------------------------


@transaction.atomic
def assign_moderation_role(*, actor, user, role):
    _require_active_user(actor)

    if not actor.is_superuser:
        raise PermissionDenied("Only a superuser may appoint moderation personnel.")

    if role not in ModerationAssignment.Role.values:
        raise ValidationError({"role": "Invalid moderation role."})

    if not user.pk:
        raise ValidationError("The appointed user must be saved.")

    user = User.objects.select_for_update().get(pk=user.pk)

    if not user.is_active:
        raise ValidationError(
            "Inactive accounts cannot receive moderation appointments."
        )

    existing = ModerationAssignment.objects.filter(
        user=user,
        role=role,
        revoked_at__isnull=True,
    ).exists()

    if existing:
        raise ValidationError("This user already holds this active moderation role.")

    assignment = ModerationAssignment.objects.create(
        user=user,
        role=role,
        assigned_by=actor,
    )

    _record_audit_event(
        actor=actor,
        event_type="moderator.role_assigned",
        description="A moderation role was assigned.",
        metadata={
            "assignment_id": assignment.pk,
            "user_id": user.pk,
            "role": role,
        },
    )

    return assignment


@transaction.atomic
def revoke_moderation_role(*, actor, assignment):
    _require_active_user(actor)

    if not actor.is_superuser:
        raise PermissionDenied("Only a superuser may revoke moderation appointments.")

    assignment = ModerationAssignment.objects.select_for_update().get(pk=assignment.pk)

    if assignment.revoked_at is not None:
        raise ValidationError("This moderation appointment has already been revoked.")

    now = timezone.now()

    assignment.revoked_at = now
    assignment.revoked_by = actor
    assignment.save(update_fields=["revoked_at", "revoked_by"])

    _record_audit_event(
        actor=actor,
        event_type="moderator.role_revoked",
        description="A moderation role was revoked.",
        metadata={
            "assignment_id": assignment.pk,
            "user_id": assignment.user_id,
            "role": assignment.role,
        },
    )

    return assignment


# ---------------------------------------------------------------------
# Report submission
# ---------------------------------------------------------------------

REPORT_TARGET_MODELS = {
    "article": Article,
    "project": Project,
    "comment": Comment,
    "profile": Profile,
    "organization": Organization,
    "user": User,
}

REPORT_TARGET_FIELDS = {
    "article": "article",
    "project": "project",
    "comment": "comment",
    "profile": "profile",
    "organization": "organization",
    "user": "reported_user",
}


@transaction.atomic
def create_report(
    *,
    reporter,
    target_type,
    target,
    reason,
    description,
):
    _require_active_user(reporter)

    expected_model = REPORT_TARGET_MODELS.get(target_type)

    if not isinstance(description, str) or not description.strip():
        raise ValidationError(
            {"description": "A meaningful report description is required."}
        )

    if expected_model is None:
        raise ValidationError({"target_type": "Unsupported moderation target."})

    if not isinstance(target, expected_model) or not target.pk:
        raise ValidationError({"target": "The supplied target is invalid or unsaved."})

    if target_type == "user" and target.pk == reporter.pk:
        raise ValidationError({"target": "You cannot report your own account."})

    target_field = REPORT_TARGET_FIELDS[target_type]

    report = ModerationReport(
        reporter=reporter,
        target_type=target_type,
        reason=reason,
        description=description.strip(),
        **{target_field: target},
    )

    report.full_clean()
    report.save()

    _record_audit_event(
        actor=reporter,
        event_type="report.submitted",
        description="A moderation report was submitted.",
        metadata={
            "report_id": report.pk,
            "target_type": target_type,
            "target_id": target.pk,
            "reason": reason,
        },
    )

    return report


# ---------------------------------------------------------------------
# Report withdrawal
# ---------------------------------------------------------------------


@transaction.atomic
def withdraw_report(*, actor, report):
    _require_active_user(actor)

    report = ModerationReport.objects.select_for_update().get(pk=report.pk)

    if report.reporter_id != actor.pk:
        raise PermissionDenied("Only the original reporter may withdraw this report.")

    if report.status not in {"pending", "under_review"}:
        raise ValidationError("Only unresolved reports may be withdrawn.")

    now = timezone.now()

    report.status = "withdrawn"
    report.withdrawn_at = now
    report.withdrawn_by = actor
    report.save(
        update_fields=[
            "status",
            "withdrawn_at",
            "withdrawn_by",
            "updated_at",
        ]
    )

    _record_audit_event(
        actor=actor,
        event_type="report.withdrawn",
        description="A moderation report was withdrawn by its reporter.",
        case=report.case,
        metadata={"report_id": report.pk},
    )

    return report


def _generate_case_reference():
    for _ in range(5):
        reference = uuid.uuid4().hex[:12].upper()

        if not ModerationCase.objects.filter(reference=reference).exists():
            return reference

    raise ValidationError(
        "Unable to generate a unique case reference. Please try again."
    )


# ---------------------------------------------------------------------
# Case creation and initial triage
# ---------------------------------------------------------------------


@transaction.atomic
def create_case(
    *,
    actor,
    report,
    summary,
    priority="normal",
):
    _require_moderation_role(
        actor,
        ModerationAssignment.Role.INVESTIGATOR,
    )

    if not summary or not summary.strip():
        raise ValidationError({"summary": "A case summary is required."})

    if priority not in ModerationCase.Priority.values:
        raise ValidationError({"priority": "Invalid case priority."})

    report = ModerationReport.objects.select_for_update().get(pk=report.pk)

    if report.case_id is not None:
        raise ValidationError("This report is already attached to a moderation case.")

    if report.status != "pending":
        raise ValidationError("Only pending reports may initiate a moderation case.")

    case = ModerationCase.objects.create(
        reference=_generate_case_reference(),
        opened_by=actor,
        assigned_to=actor,
        summary=summary.strip(),
        priority=priority,
        status="investigating",
    )

    report.case = case
    report.status = "under_review"
    report.save(update_fields=["case", "status", "updated_at"])

    _record_audit_event(
        actor=actor,
        event_type="case.created",
        description="A moderation case was opened from a report.",
        case=case,
        metadata={
            "report_id": report.pk,
            "priority": priority,
        },
    )

    return case


# ---------------------------------------------------------------------
# Case investigation and assignment
# ---------------------------------------------------------------------


@transaction.atomic
def assign_case_investigator(*, actor, case, investigator):
    """
    Transfer investigative responsibility.

    Only an active superuser may reassign a case.
    The incoming investigator must hold an active appointment.
    """
    _require_active_user(actor)

    if not actor.is_superuser:
        raise PermissionDenied("Only a superuser may reassign an investigation.")

    case = ModerationCase.objects.select_for_update().get(pk=case.pk)
    investigator = User.objects.select_for_update().get(pk=investigator.pk)

    if not investigator.is_active:
        raise ValidationError("An inactive account cannot investigate a case.")

    if not ModerationAssignment.objects.filter(
        user=investigator,
        role=ModerationAssignment.Role.INVESTIGATOR,
        revoked_at__isnull=True,
    ).exists():
        raise ValidationError(
            "The appointed investigator must hold an active investigator role."
        )

    if case.status not in {
        ModerationCase.Status.OPEN,
        ModerationCase.Status.INVESTIGATING,
    }:
        raise ValidationError("Only open or investigating cases may be reassigned.")

    previous_assignee_id = case.assigned_to_id

    case.assigned_to = investigator
    case.status = ModerationCase.Status.INVESTIGATING
    case.save(update_fields=["assigned_to", "status", "updated_at"])

    _record_audit_event(
        actor=actor,
        event_type="case.investigator_assigned",
        description="Investigative responsibility was assigned or transferred.",
        case=case,
        metadata={
            "previous_assignee_id": previous_assignee_id,
            "new_assignee_id": investigator.pk,
        },
    )

    return case


def _require_case_investigator(*, actor, case):
    _require_moderation_role(
        actor,
        ModerationAssignment.Role.INVESTIGATOR,
    )

    if case.assigned_to_id != actor.pk:
        raise PermissionDenied(
            "Only the investigator assigned to this case may perform this operation."
        )


@transaction.atomic
def add_case_evidence(
    *,
    actor,
    case,
    evidence_type,
    description,
    reference_url="",
):
    _require_active_user(actor)

    case = ModerationCase.objects.select_for_update().get(pk=case.pk)
    _require_case_investigator(actor=actor, case=case)

    if case.status != ModerationCase.Status.INVESTIGATING:
        raise ValidationError(
            "Evidence may only be added during an active investigation."
        )

    if not isinstance(description, str) or not description.strip():
        raise ValidationError({"description": "An evidence description is required."})

    evidence = ModerationEvidence(
        case=case,
        evidence_type=evidence_type,
        description=description.strip(),
        reference_url=reference_url.strip() if reference_url else "",
        recorded_by=actor,
    )

    evidence.full_clean()
    evidence.save()

    _record_audit_event(
        actor=actor,
        event_type="case.evidence_recorded",
        description="Evidence was added to the moderation case.",
        case=case,
        metadata={
            "evidence_id": evidence.pk,
            "evidence_type": evidence_type,
        },
    )

    return evidence


@transaction.atomic
def submit_case_for_decision(*, actor, case):
    """
    The investigator concludes their investigation and submits
    the case for independent adjudication.
    """
    _require_active_user(actor)

    case = ModerationCase.objects.select_for_update().get(pk=case.pk)
    _require_case_investigator(actor=actor, case=case)

    if case.status != ModerationCase.Status.INVESTIGATING:
        raise ValidationError("Only an actively investigated case may be submitted.")

    unresolved_reports = case.reports.filter(
        status=ModerationReport.Status.UNDER_REVIEW
    ).count()

    if unresolved_reports == 0:
        raise ValidationError(
            "The case must contain at least one report awaiting a decision."
        )

    case.status = ModerationCase.Status.AWAITING_DECISION
    case.save(update_fields=["status", "updated_at"])

    _record_audit_event(
        actor=actor,
        event_type="case.submitted_for_decision",
        description="The investigation was submitted for independent decision.",
        case=case,
        metadata={
            "reports_awaiting_decision": unresolved_reports,
        },
    )

    return case


# ---------------------------------------------------------------------
# Independent adjudication
# ---------------------------------------------------------------------


ACCOUNT_ACTION_TYPES = {
    ModerationAction.ActionType.ACCOUNT_RESTRICTION,
    ModerationAction.ActionType.ACCOUNT_SUSPENSION,
    ModerationAction.ActionType.ACCOUNT_TERMINATION,
}

CONTENT_ACTION_TYPES = {
    ModerationAction.ActionType.CONTENT_RESTRICTION,
    ModerationAction.ActionType.CONTENT_REMOVAL,
}


def _validate_action_target(report, action_type):
    if (
        action_type in ACCOUNT_ACTION_TYPES
        and report.target_type != ModerationReport.TargetType.USER
    ):
        raise ValidationError(
            {"action_type": "Account sanctions require a user report target."}
        )

    if action_type in CONTENT_ACTION_TYPES and report.target_type not in {
        ModerationReport.TargetType.ARTICLE,
        ModerationReport.TargetType.PROJECT,
        ModerationReport.TargetType.COMMENT,
        ModerationReport.TargetType.PROFILE,
        ModerationReport.TargetType.ORGANIZATION,
    }:
        raise ValidationError(
            {
                "action_type": "This content sanction is incompatible with the report target."
            }
        )


@transaction.atomic
def decide_moderation_report(
    *,
    actor,
    report,
    finding,
    action_type,
    rationale,
    expires_at=None,
):
    """
    Record one independent decision for one report.

    This records the decision. It does NOT execute the sanction.
    """
    _require_moderation_role(
        actor,
        ModerationAssignment.Role.DECISION_MAKER,
    )

    report = (
        ModerationReport.objects.select_for_update(of=("self",))
        .select_related("case")
        .get(pk=report.pk)
    )

    if not report.case_id:
        raise ValidationError(
            "A report must belong to a case before it can be decided."
        )

    case = ModerationCase.objects.select_for_update().get(pk=report.case_id)

    if case.status != ModerationCase.Status.AWAITING_DECISION:
        raise ValidationError("The case is not awaiting a decision.")

    if report.status != ModerationReport.Status.UNDER_REVIEW:
        raise ValidationError("Only reports under review may receive a decision.")

    if actor.pk in {case.opened_by_id, case.assigned_to_id}:
        raise PermissionDenied("An investigator or case opener cannot decide the case.")

    if report.actions.filter(reversal__isnull=True).exists():
        raise ValidationError("This report already has a recorded decision.")

    if finding not in ModerationAction.Finding.values:
        raise ValidationError({"finding": "Invalid decision finding."})

    if action_type not in ModerationAction.ActionType.values:
        raise ValidationError({"action_type": "Invalid moderation action."})

    if not isinstance(rationale, str) or not rationale.strip():
        raise ValidationError({"rationale": "A reasoned decision is required."})

    _validate_action_target(report, action_type)

    action = ModerationAction(
        case=case,
        report=report,
        finding=finding,
        action_type=action_type,
        rationale=rationale.strip(),
        authorized_by=actor,
        effective_at=timezone.now(),
        expires_at=expires_at,
    )

    action.full_clean()
    action.save()

    if finding == ModerationAction.Finding.VIOLATION:
        report.status = ModerationReport.Status.ACCEPTED
    else:
        report.status = ModerationReport.Status.DISMISSED

    report.save(update_fields=["status", "updated_at"])

    remaining_reports = case.reports.filter(
        status=ModerationReport.Status.UNDER_REVIEW
    ).exists()

    if not remaining_reports:
        has_violation = case.reports.filter(
            status=ModerationReport.Status.ACCEPTED,
        ).exists()

        case.status = (
            ModerationCase.Status.ACTIONED
            if has_violation
            else ModerationCase.Status.DISMISSED
        )
        case.save(update_fields=["status", "updated_at"])

    _record_audit_event(
        actor=actor,
        event_type="report.decided",
        description="A moderation report received an independent decision.",
        case=case,
        metadata={
            "report_id": report.pk,
            "action_id": action.pk,
            "finding": finding,
            "action_type": action_type,
        },
    )

    return action


# ---------------------------------------------------------------------
# Explicit case closure
# ---------------------------------------------------------------------


@transaction.atomic
def close_moderation_case(*, actor, case, resolution_summary):
    _require_active_user(actor)

    case = ModerationCase.objects.select_for_update().get(pk=case.pk)
    _require_case_investigator(actor=actor, case=case)

    if case.status not in {
        ModerationCase.Status.ACTIONED,
        ModerationCase.Status.DISMISSED,
    }:
        raise ValidationError("Only fully adjudicated cases may be closed.")

    if not isinstance(resolution_summary, str) or not resolution_summary.strip():
        raise ValidationError({"resolution_summary": "A closure summary is required."})

    if case.reports.filter(
        status__in=[
            ModerationReport.Status.PENDING,
            ModerationReport.Status.UNDER_REVIEW,
        ]
    ).exists():
        raise ValidationError("A case with unresolved reports cannot be closed.")

    if case.reports.filter(
        actions__appeals__status__in=[
            ModerationAppeal.Status.SUBMITTED,
            ModerationAppeal.Status.UNDER_REVIEW,
        ]
    ).exists():
        raise ValidationError("A case with a pending appeal cannot be closed.")

    case.status = ModerationCase.Status.CLOSED
    case.resolution_summary = resolution_summary.strip()
    case.closed_at = timezone.now()
    case.save(
        update_fields=[
            "status",
            "resolution_summary",
            "closed_at",
            "updated_at",
        ]
    )

    _record_audit_event(
        actor=actor,
        event_type="case.closed",
        description="The moderation case was formally closed.",
        case=case,
        metadata={
            "resolution_summary": resolution_summary.strip(),
        },
    )

    return case


def _is_active_organization_representative(*, actor, organization):
    return Membership.objects.filter(
        organization=organization,
        user=actor,
        status=Membership.Status.ACTIVE,
        role__in=[
            Membership.Role.OWNER,
            Membership.Role.ADMINISTRATOR,
        ],
    ).exists()


def _can_appeal_report(*, actor, report):
    if report.target_type == ModerationReport.TargetType.USER:
        return report.reported_user_id == actor.pk

    if report.target_type == ModerationReport.TargetType.PROFILE:
        return report.profile.user_id == actor.pk

    if report.target_type == ModerationReport.TargetType.COMMENT:
        return report.comment.author.user_id == actor.pk

    if report.target_type == ModerationReport.TargetType.ARTICLE:
        article = report.article

        if article.author.user_id == actor.pk:
            return True

        return bool(
            article.organization_id
            and _is_active_organization_representative(
                actor=actor,
                organization=article.organization,
            )
        )

    if report.target_type == ModerationReport.TargetType.PROJECT:
        project = report.project

        if project.creator.user_id == actor.pk:
            return True

        if ProjectMembership.objects.filter(
            project=project,
            user=actor,
            status=ProjectMembership.Status.ACTIVE,
            role__in=[
                ProjectMembership.Role.OWNER,
                ProjectMembership.Role.MANAGER,
            ],
        ).exists():
            return True

        return bool(
            project.organization_id
            and _is_active_organization_representative(
                actor=actor,
                organization=project.organization,
            )
        )

    if report.target_type == ModerationReport.TargetType.ORGANIZATION:
        return _is_active_organization_representative(
            actor=actor,
            organization=report.organization,
        )

    return False


def submit_moderation_appeal(*, actor, action, reason):
    _require_active_user(actor)

    if not isinstance(reason, str) or not reason.strip():
        raise ValidationError("An appeal reason is required.")

    with transaction.atomic():
        action = (
            ModerationAction.objects.select_for_update(of=("self",))
            .select_related("report__case")
            .get(pk=action.pk)
        )

        report = action.report
        case = report.case

        if case is None:
            raise ValidationError("An appeal requires a moderation case.")

        if action.action_type == ModerationAction.ActionType.NO_ACTION:
            raise ValidationError("A no-action decision cannot be appealed.")

        if ModerationActionReversal.objects.filter(action=action).exists():
            raise ValidationError("This moderation action has already been reversed.")

        if report.status != ModerationReport.Status.ACCEPTED:
            raise ValidationError("Only an accepted moderation report can be appealed.")

        if not _can_appeal_report(actor=actor, report=report):
            raise PermissionDenied(
                "You are not authorized to appeal this moderation action."
            )

        if ModerationAppeal.objects.filter(
            action=action,
            status__in=[
                ModerationAppeal.Status.SUBMITTED,
                ModerationAppeal.Status.UNDER_REVIEW,
            ],
        ).exists():
            raise ValidationError(
                "An unresolved appeal already exists for this action."
            )

        appeal = ModerationAppeal(
            action=action,
            appellant=actor,
            reason=reason.strip(),
            status=ModerationAppeal.Status.SUBMITTED,
        )
        appeal.full_clean()
        appeal.save()

        # case.status = ModerationCase.Status.APPEALED
        # case.save(update_fields=["status", "updated_at"])
        case.status = ModerationCase.Status.APPEALED
        case.closed_at = None
        case.resolution_summary = ""
        case.save(
            update_fields=[
                "status",
                "closed_at",
                "resolution_summary",
                "updated_at",
            ]
        )

        _record_audit_event(
            actor=actor,
            case=case,
            event_type="appeal_submitted",
            description="An affected party submitted an appeal.",
            metadata={
                "appeal_id": appeal.pk,
                "action_id": action.pk,
                "report_id": report.pk,
            },
        )

        case = ModerationCase.objects.select_for_update().get(pk=report.case_id)

        return appeal


def withdraw_moderation_appeal(*, actor, appeal):
    _require_active_user(actor)

    with transaction.atomic():
        appeal = (
            ModerationAppeal.objects.select_for_update(of=("self",))
            .select_related("action__report__case")
            .get(pk=appeal.pk)
        )

        if appeal.appellant_id != actor.pk:
            raise PermissionDenied("Only the appellant may withdraw this appeal.")

        if appeal.status != ModerationAppeal.Status.SUBMITTED:
            raise ValidationError(
                "Only an appeal that has not entered review may be withdrawn."
            )

        case = appeal.action.report.case

        appeal.status = ModerationAppeal.Status.WITHDRAWN
        appeal.resolved_at = timezone.now()
        appeal.full_clean()
        appeal.save(update_fields=["status", "resolved_at"])

        has_pending_appeals = ModerationAppeal.objects.filter(
            action__report__case=case,
            status__in=[
                ModerationAppeal.Status.SUBMITTED,
                ModerationAppeal.Status.UNDER_REVIEW,
            ],
        ).exists()

        if not has_pending_appeals:
            has_violation = case.reports.filter(
                status=ModerationReport.Status.ACCEPTED,
            ).exists()

            case.status = (
                ModerationCase.Status.ACTIONED
                if has_violation
                else ModerationCase.Status.DISMISSED
            )
            case.save(update_fields=["status", "updated_at"])

        _record_audit_event(
            actor=actor,
            case=case,
            event_type="appeal_withdrawn",
            description="The appellant withdrew the appeal.",
            metadata={"appeal_id": appeal.pk},
        )

        case = ModerationCase.objects.select_for_update().get(
            pk=appeal.action.report.case_id
        )

        return appeal


def _require_independent_appeal_reviewer(*, actor, appeal):
    _require_moderation_role(
        actor,
        ModerationAssignment.Role.APPEAL_REVIEWER,
    )

    action = appeal.action
    case = action.report.case

    if actor.pk in {
        appeal.appellant_id,
        action.authorized_by_id,
        case.opened_by_id,
        case.assigned_to_id,
    }:
        raise PermissionDenied(
            "A participant in the original decision cannot review its appeal."
        )

    if ModerationEvidence.objects.filter(
        case=case,
        recorded_by=actor,
    ).exists():
        raise PermissionDenied("An evidence contributor cannot review this appeal.")


def start_moderation_appeal_review(*, actor, appeal):
    _require_active_user(actor)

    with transaction.atomic():
        appeal = (
            ModerationAppeal.objects.select_for_update(of=("self",))
            .select_related("action__report__case")
            .get(pk=appeal.pk)
        )

        _require_independent_appeal_reviewer(
            actor=actor,
            appeal=appeal,
        )

        if appeal.status != ModerationAppeal.Status.SUBMITTED:
            raise ValidationError("Only a submitted appeal can enter review.")

        appeal.status = ModerationAppeal.Status.UNDER_REVIEW
        appeal.full_clean()
        appeal.save(update_fields=["status"])

        _record_audit_event(
            actor=actor,
            case=appeal.action.report.case,
            event_type="appeal_review_started",
            description="An independent appeal reviewer began review.",
            metadata={"appeal_id": appeal.pk},
        )

        case = ModerationCase.objects.select_for_update().get(
            pk=appeal.action.report.case_id
        )

        return appeal


def review_moderation_appeal(*, actor, appeal, outcome, response):
    _require_active_user(actor)

    if not isinstance(response, str) or not response.strip():
        raise ValidationError("An appeal decision requires a response.")

    allowed_outcomes = {
        ModerationAppeal.Status.UPHELD,
        ModerationAppeal.Status.OVERTURNED,
    }

    if outcome not in allowed_outcomes:
        raise ValidationError("Invalid appeal outcome.")

    with transaction.atomic():
        appeal = (
            ModerationAppeal.objects.select_for_update(of=("self",))
            .select_related("action__report__case")
            .get(pk=appeal.pk)
        )

        _require_independent_appeal_reviewer(
            actor=actor,
            appeal=appeal,
        )

        if appeal.status != ModerationAppeal.Status.UNDER_REVIEW:
            raise ValidationError("The appeal must be under review before a decision.")

        action = appeal.action
        report = action.report
        case = report.case

        appeal.status = outcome
        appeal.reviewed_by = actor
        appeal.response = response.strip()
        appeal.resolved_at = timezone.now()
        appeal.full_clean()
        appeal.save(
            update_fields=[
                "status",
                "reviewed_by",
                "response",
                "resolved_at",
            ]
        )

        if outcome == ModerationAppeal.Status.OVERTURNED:
            if ModerationActionReversal.objects.filter(action=action).exists():
                raise ValidationError(
                    "This moderation action has already been reversed."
                )

            reversal = ModerationActionReversal(
                action=action,
                appeal=appeal,
                reversed_by=actor,
                rationale=response.strip(),
            )
            reversal.full_clean()
            reversal.save()

            report.status = ModerationReport.Status.UNDER_REVIEW
            report.save(update_fields=["status", "updated_at"])

            pending_appeals = ModerationAppeal.objects.filter(
                action__report__case=case,
                status__in=[
                    ModerationAppeal.Status.SUBMITTED,
                    ModerationAppeal.Status.UNDER_REVIEW,
                ],
            ).exists()

            case.status = (
                ModerationCase.Status.APPEALED
                if pending_appeals
                else ModerationCase.Status.INVESTIGATING
            )
            case.resolution_summary = ""
            case.closed_at = None
            case.save(
                update_fields=[
                    "status",
                    "resolution_summary",
                    "closed_at",
                    "updated_at",
                ]
            )

        else:
            pending_appeals = ModerationAppeal.objects.filter(
                action__report__case=case,
                status__in=[
                    ModerationAppeal.Status.SUBMITTED,
                    ModerationAppeal.Status.UNDER_REVIEW,
                ],
            ).exists()

            if not pending_appeals:
                has_violation = case.reports.filter(
                    status=ModerationReport.Status.ACCEPTED,
                ).exists()

                case.status = (
                    ModerationCase.Status.ACTIONED
                    if has_violation
                    else ModerationCase.Status.DISMISSED
                )
                case.save(update_fields=["status", "updated_at"])

        _record_audit_event(
            actor=actor,
            case=case,
            event_type=(
                "appeal_overturned"
                if outcome == ModerationAppeal.Status.OVERTURNED
                else "appeal_upheld"
            ),
            description="An independent reviewer decided the appeal.",
            metadata={
                "appeal_id": appeal.pk,
                "action_id": action.pk,
                "outcome": outcome,
            },
        )

        case = ModerationCase.objects.select_for_update().get(
            pk=appeal.action.report.case_id
        )

        return appeal
