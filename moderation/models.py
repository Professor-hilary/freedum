from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class ModerationCase(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        INVESTIGATING = "investigating", "Investigating"
        AWAITING_DECISION = "awaiting_decision", "Awaiting decision"
        ACTIONED = "actioned", "Actioned"
        DISMISSED = "dismissed", "Dismissed"
        APPEALED = "appealed", "Appealed"
        CLOSED = "closed", "Closed"

    class Priority(models.TextChoices):
        LOW = "low", "Low"
        NORMAL = "normal", "Normal"
        HIGH = "high", "High"
        URGENT = "urgent", "Urgent"

    reference = models.CharField(max_length=32, unique=True)
    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.OPEN,
    )
    priority = models.CharField(
        max_length=12,
        choices=Priority.choices,
        default=Priority.NORMAL,
    )

    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="assigned_moderation_cases",
    )

    opened_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="opened_moderation_cases",
    )

    summary = models.CharField(max_length=240)
    resolution_summary = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["status", "priority", "created_at"],
                name="mod_case_queue_idx",
            ),
            models.Index(
                fields=["assigned_to", "status"],
                name="mod_case_assignee_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    status__in=[
                        "open",
                        "investigating",
                        "awaiting_decision",
                        "actioned",
                        "dismissed",
                        "appealed",
                        "closed",
                    ]
                ),
                name="mod_case_valid_status",
            ),
            models.CheckConstraint(
                condition=Q(
                    priority__in=[
                        "low",
                        "normal",
                        "high",
                        "urgent",
                    ]
                ),
                name="mod_case_valid_priority",
            ),
            models.CheckConstraint(
                condition=(
                    Q(status="closed", closed_at__isnull=False)
                    | (~Q(status="closed") & Q(closed_at__isnull=True))
                ),
                name="mod_case_closed_timestamp",
            ),
        ]

    def __str__(self):
        return self.reference


class ModerationReport(models.Model):
    class TargetType(models.TextChoices):
        ARTICLE = "article", "Article"
        PROJECT = "project", "Project"
        COMMENT = "comment", "Comment"
        PROFILE = "profile", "Profile"
        ORGANIZATION = "organization", "Organization"
        USER = "user", "User"

    class Reason(models.TextChoices):
        SPAM = "spam", "Spam"
        HARASSMENT = "harassment", "Harassment"
        IMPERSONATION = "impersonation", "Impersonation"
        COPYRIGHT = "copyright", "Copyright infringement"
        MISINFORMATION = "misinformation", "Misleading information"
        INAPPROPRIATE = "inappropriate", "Inappropriate content"
        PRIVACY = "privacy", "Privacy violation"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        UNDER_REVIEW = "under_review", "Under review"
        ACCEPTED = "accepted", "Accepted"
        DISMISSED = "dismissed", "Dismissed"
        WITHDRAWN = "withdrawn", "Withdrawn"

    case = models.ForeignKey(
        ModerationCase,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reports",
    )

    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="moderation_reports",
    )

    target_type = models.CharField(max_length=20, choices=TargetType.choices)

    article = models.ForeignKey(
        "publishing.Article",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="moderation_reports",
    )
    project = models.ForeignKey(
        "portfolio.Project",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="moderation_reports",
    )
    comment = models.ForeignKey(
        "community.Comment",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="moderation_reports",
    )
    profile = models.ForeignKey(
        "profiles.Profile",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="moderation_reports",
    )
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="moderation_reports",
    )
    reported_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reports_against",
    )

    reason = models.CharField(max_length=24, choices=Reason.choices)
    description = models.TextField()
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
    )

    withdrawn_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    withdrawn_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="withdrawn_moderation_reports",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(
                        target_type="article",
                        article__isnull=False,
                        project__isnull=True,
                        comment__isnull=True,
                        profile__isnull=True,
                        organization__isnull=True,
                        reported_user__isnull=True,
                    )
                    | Q(
                        target_type="project",
                        article__isnull=True,
                        project__isnull=False,
                        comment__isnull=True,
                        profile__isnull=True,
                        organization__isnull=True,
                        reported_user__isnull=True,
                    )
                    | Q(
                        target_type="comment",
                        article__isnull=True,
                        project__isnull=True,
                        comment__isnull=False,
                        profile__isnull=True,
                        organization__isnull=True,
                        reported_user__isnull=True,
                    )
                    | Q(
                        target_type="profile",
                        article__isnull=True,
                        project__isnull=True,
                        comment__isnull=True,
                        profile__isnull=False,
                        organization__isnull=True,
                        reported_user__isnull=True,
                    )
                    | Q(
                        target_type="organization",
                        article__isnull=True,
                        project__isnull=True,
                        comment__isnull=True,
                        profile__isnull=True,
                        organization__isnull=False,
                        reported_user__isnull=True,
                    )
                    | Q(
                        target_type="user",
                        article__isnull=True,
                        project__isnull=True,
                        comment__isnull=True,
                        profile__isnull=True,
                        organization__isnull=True,
                        reported_user__isnull=False,
                    )
                ),
                name="mod_report_target_match",
            ),
            models.CheckConstraint(
                condition=Q(
                    reason__in=[
                        "spam",
                        "harassment",
                        "impersonation",
                        "copyright",
                        "misinformation",
                        "inappropriate",
                        "privacy",
                        "other",
                    ]
                ),
                name="mod_report_valid_reason",
            ),
            models.CheckConstraint(
                condition=Q(
                    status__in=[
                        "pending",
                        "under_review",
                        "accepted",
                        "dismissed",
                        "withdrawn",
                    ]
                ),
                name="mod_report_valid_status",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        status="withdrawn",
                        withdrawn_at__isnull=False,
                        withdrawn_by__isnull=False,
                    )
                    | (
                        ~models.Q(status="withdrawn")
                        & models.Q(withdrawn_at__isnull=True)
                        & models.Q(withdrawn_by__isnull=True)
                    )
                ),
                name="mod_report_withdrawal_pair",
            ),
        ]
        indexes = [
            models.Index(
                fields=["status", "created_at"],
                name="mod_report_queue_idx",
            ),
            models.Index(
                fields=["reporter", "created_at"],
                name="mod_reporter_idx",
            ),
        ]

    def clean(self):
        super().clean()

        target_fields = {
            self.TargetType.ARTICLE: self.article_id,
            self.TargetType.PROJECT: self.project_id,
            self.TargetType.COMMENT: self.comment_id,
            self.TargetType.PROFILE: self.profile_id,
            self.TargetType.ORGANIZATION: self.organization_id,
            self.TargetType.USER: self.reported_user_id,
        }

        selected_target = target_fields.get(self.target_type)

        if not selected_target:
            raise ValidationError(
                {"target_type": "Select exactly one valid report target."}
            )

        if (
            self.target_type == self.TargetType.USER
            and self.reporter_id == self.reported_user_id
        ):
            raise ValidationError(
                {"reported_user": "You cannot report your own account."}
            )

    def __str__(self):
        return f"{self.get_target_type_display()} report #{self.pk}"


class ModerationEvidence(models.Model):
    class EvidenceType(models.TextChoices):
        NOTE = "note", "Investigation note"
        URL = "url", "External reference"
        SNAPSHOT = "snapshot", "Content snapshot"
        FILE = "file", "File reference"

    case = models.ForeignKey(
        ModerationCase,
        on_delete=models.PROTECT,
        related_name="evidence",
    )
    evidence_type = models.CharField(
        max_length=12,
        choices=EvidenceType.choices,
    )
    description = models.TextField()
    reference_url = models.URLField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="recorded_moderation_evidence",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"Evidence #{self.pk} - {self.case.reference}"

    def clean(self):
        super().clean()

        if (
            self.evidence_type
            in {
                self.EvidenceType.URL,
                self.EvidenceType.FILE,
                self.EvidenceType.SNAPSHOT,
            }
            and not self.reference_url
        ):
            raise ValidationError(
                {
                    "reference_url": (
                        "A reference URL is required for this evidence type."
                    )
                }
            )


class ModerationAction(models.Model):
    class ActionType(models.TextChoices):
        WARNING = "warning", "Warning"
        CONTENT_RESTRICTION = "content_restriction", "Content restriction"
        CONTENT_REMOVAL = "content_removal", "Content removal"
        ACCOUNT_RESTRICTION = "account_restriction", "Account restriction"
        ACCOUNT_SUSPENSION = "account_suspension", "Account suspension"
        ACCOUNT_TERMINATION = "account_termination", "Account termination"
        NO_ACTION = "no_action", "No action"

    case = models.ForeignKey(
        ModerationCase,
        on_delete=models.PROTECT,
        related_name="actions",
    )
    action_type = models.CharField(
        max_length=24,
        choices=ActionType.choices,
    )
    rationale = models.TextField()

    authorized_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="authorized_moderation_actions",
    )

    effective_at = models.DateTimeField()
    expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    report = models.ForeignKey(
        "moderation.ModerationReport",
        on_delete=models.PROTECT,
        related_name="actions",
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(expires_at__isnull=True)
                    | Q(expires_at__gt=models.F("effective_at"))
                ),
                name="mod_action_valid_expiry",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(finding="violation") | models.Q(action_type="no_action")
                ),
                name="mod_finding_action_compat",
            ),
            models.CheckConstraint(
                condition=Q(
                    finding__in=[
                        "violation",
                        "no_violation",
                        "insufficient_evidence",
                    ]
                ),
                name="mod_action_valid_finding",
            ),
        ]

    def __str__(self):
        return f"{self.get_action_type_display()} - {self.case.reference}"

    def clean(self):
        super().clean()

        if (
            self.expires_at
            and self.effective_at
            and self.expires_at <= self.effective_at
        ):
            raise ValidationError(
                {"expires_at": "Expiry must follow the effective date."}
            )

        if self.case_id and self.report_id and self.report.case_id != self.case_id:
            raise ValidationError(
                {"report": "The report must belong to the selected case."}
            )

        if (
            self.finding != self.Finding.VIOLATION
            and self.action_type != self.ActionType.NO_ACTION
        ):
            raise ValidationError(
                {"action_type": ("A sanction requires an established violation.")}
            )

    class Finding(models.TextChoices):
        VIOLATION = "violation", "Violation established"
        NO_VIOLATION = "no_violation", "No violation established"
        INSUFFICIENT_EVIDENCE = (
            "insufficient_evidence",
            "Insufficient evidence",
        )

    finding = models.CharField(
        max_length=24,
        choices=Finding.choices,
        default=Finding.INSUFFICIENT_EVIDENCE,
    )


class ModerationAppeal(models.Model):
    class Status(models.TextChoices):
        SUBMITTED = "submitted", "Submitted"
        UNDER_REVIEW = "under_review", "Under review"
        UPHELD = "upheld", "Original decision upheld"
        OVERTURNED = "overturned", "Original decision overturned"
        WITHDRAWN = "withdrawn", "Withdrawn"

    action = models.ForeignKey(
        ModerationAction,
        on_delete=models.PROTECT,
        related_name="appeals",
    )
    appellant = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="moderation_appeals",
    )
    reason = models.TextField()
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.SUBMITTED,
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reviewed_moderation_appeals",
    )
    response = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["action"],
                condition=Q(status__in=["submitted", "under_review"]),
                name="mod_one_pending_appeal",
            ),
        ]

    def clean(self):
        super().clean()

        if self.reviewed_by_id and self.appellant_id:
            if self.reviewed_by_id == self.appellant_id:
                raise ValidationError(
                    {"reviewed_by": ("An appellant cannot review their own appeal.")}
                )

        if (
            self.action_id
            and self.reviewed_by_id
            and self.reviewed_by_id == self.action.authorized_by_id
        ):
            raise ValidationError(
                {
                    "reviewed_by": (
                        "The original decision-maker cannot review its appeal."
                    )
                }
            )

        if self.resolved_at and self.status in {
            self.Status.SUBMITTED,
            self.Status.UNDER_REVIEW,
        }:
            raise ValidationError(
                {"resolved_at": "A pending appeal cannot have a resolution date."}
            )

        if (
            self.status
            in {
                self.Status.UPHELD,
                self.Status.OVERTURNED,
                self.Status.WITHDRAWN,
            }
            and not self.resolved_at
        ):
            raise ValidationError(
                {"resolved_at": "A completed appeal requires a resolution date."}
            )

    def __str__(self):
        return f"Appeal #{self.pk} u2014 {self.action.case.reference}"


class ModerationActionReversal(models.Model):
    action = models.OneToOneField(
        ModerationAction,
        on_delete=models.PROTECT,
        related_name="reversal",
    )
    appeal = models.OneToOneField(
        ModerationAppeal,
        on_delete=models.PROTECT,
        related_name="reversal",
    )
    reversed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="moderation_action_reversals",
    )
    rationale = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def clean(self):
        super().clean()

        if self.action_id and self.appeal_id:
            if self.appeal.action_id != self.action_id:
                raise ValidationError(
                    {"appeal": "The appeal must concern this action."}
                )

            if self.appeal.status != ModerationAppeal.Status.OVERTURNED:
                raise ValidationError(
                    {"appeal": "Only an overturned appeal can reverse an action."}
                )

            if self.appeal.reviewed_by_id != self.reversed_by_id:
                raise ValidationError(
                    {"reversed_by": "The appeal reviewer must record the reversal."}
                )

        if not self.rationale or not self.rationale.strip():
            raise ValidationError({"rationale": "A reversal rationale is required."})

    def __str__(self):
        return f"Reversal of moderation action #{self.action_id}"


class ModerationAuditEvent(models.Model):
    case = models.ForeignKey(
        ModerationCase,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="audit_events",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="moderation_audit_events",
    )
    event_type = models.CharField(max_length=64)
    description = models.TextField()
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        indexes = [
            models.Index(
                fields=["case", "created_at"],
                name="mod_audit_case_time_idx",
            ),
            models.Index(
                fields=["actor", "created_at"],
                name="mod_audit_actor_time_idx",
            ),
        ]

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValidationError("Moderation audit events are immutable.")

        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Moderation audit events cannot be deleted.")

    def __str__(self):
        reference = self.case.reference if self.case_id else "Global"
        return f"{self.event_type} - {reference}"


class ModerationAssignment(models.Model):
    class Role(models.TextChoices):
        INVESTIGATOR = "investigator", "Investigator"
        DECISION_MAKER = "decision_maker", "Decision-maker"
        APPEAL_REVIEWER = "appeal_reviewer", "Appeal reviewer"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="moderation_assignments",
    )
    role = models.CharField(
        max_length=24,
        choices=Role.choices,
    )
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="appointed_moderators",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="revoked_moderation_assignments",
    )

    class Meta:
        ordering = ["user__username", "role"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "role"],
                condition=Q(revoked_at__isnull=True),
                name="mod_unique_active_assignment",
            ),
            models.CheckConstraint(
                condition=(
                    Q(revoked_at__isnull=True, revoked_by__isnull=True)
                    | Q(revoked_at__isnull=False, revoked_by__isnull=False)
                ),
                name="mod_assignment_revocation_pair",
            ),
            models.CheckConstraint(
                condition=Q(
                    role__in=[
                        "investigator",
                        "decision_maker",
                        "appeal_reviewer",
                    ]
                ),
                name="mod_assignment_valid_role",
            ),
        ]
        indexes = [
            models.Index(
                fields=["user", "role", "revoked_at"],
                name="mod_assignment_user_idx",
            ),
        ]

    def __str__(self):
        return f"{self.user} u2014 {self.get_role_display()}"
