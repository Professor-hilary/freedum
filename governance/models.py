from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone


class PolicyType(models.TextChoices):
    CONSTITUTIONAL = "constitutional", "Constitutional"
    EDITORIAL = "editorial", "Editorial"
    CONDUCT = "conduct", "Contributor Conduct"
    PRIVACY = "privacy", "Privacy"
    MODERATION = "moderation", "Moderation"
    PUBLICATION = "publication", "Publication"
    ORGANIZATIONAL = "organizational", "Organizational"
    FINANCIAL = "financial", "Financial"
    TECHNICAL = "technical", "Technical"
    OTHER = "other", "Other"


class Scope(models.TextChoices):
    PLATFORM = "platform", "Platform-wide"
    DIVISION = "division", "Editorial Division"
    ORGANIZATION = "organization", "Organization"


class GovernancePolicy(models.Model):
    title = models.CharField(max_length=240)
    slug = models.SlugField(max_length=180, unique=True)
    policy_type = models.CharField(
        max_length=24,
        choices=PolicyType.choices,
        default=PolicyType.OTHER,
    )
    scope = models.CharField(
        max_length=20,
        choices=Scope.choices,
        default=Scope.PLATFORM,
    )
    description = models.TextField(blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="governance_policies_created",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    division = models.ForeignKey(
        "taxonomy.EditorialDivision",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="governance_policies",
    )

    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="governance_policies",
    )

    class Meta:
        ordering = ("title",)
        indexes = [
            models.Index(
                fields=["policy_type", "scope"],
                name="gov_policy_type_scope_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(policy_type__in=[value for value, _ in PolicyType.choices]),
                name="gov_policy_valid_type",
            ),
            models.CheckConstraint(
                condition=Q(scope__in=[value for value, _ in Scope.choices]),
                name="gov_policy_valid_scope",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        scope="platform",
                        division__isnull=True,
                        organization__isnull=True,
                    )
                    | Q(
                        scope="division",
                        division__isnull=False,
                        organization__isnull=True,
                    )
                    | Q(
                        scope="organization",
                        division__isnull=True,
                        organization__isnull=False,
                    )
                ),
                name="gov_policy_scope_target_valid",
            ),
        ]

    def clean(self):
        super().clean()

        if self.scope == Scope.PLATFORM:
            if self.division_id or self.organization_id:
                raise ValidationError(
                    "Platform policies cannot target a division or organization."
                )

        elif self.scope == Scope.DIVISION:
            if not self.division_id or self.organization_id:
                raise ValidationError(
                    "Division policies require a division and cannot target an organization."
                )

        elif self.scope == Scope.ORGANIZATION:
            if not self.organization_id or self.division_id:
                raise ValidationError(
                    "Organization policies require an organization and cannot target a division."
                )

        else:
            raise ValidationError({"scope": "Invalid policy scope."})

    def __str__(self):
        return self.title


class GovernancePolicyVersion(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        UNDER_REVIEW = "under_review", "Under Review"
        APPROVED = "approved", "Approved"
        ACTIVE = "active", "Active"
        REJECTED = "rejected", "Rejected"
        SUPERSEDED = "superseded", "Superseded"
        RETIRED = "retired", "Retired"
        REVISION_REQUESTED = "revision_requested", "Revision Requested"

    policy = models.ForeignKey(
        GovernancePolicy,
        on_delete=models.PROTECT,
        related_name="versions",
    )
    version_number = models.PositiveIntegerField()

    title = models.CharField(max_length=240)
    content = models.TextField()
    change_summary = models.TextField(blank=True)

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
    )

    authored_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="governance_policy_versions_authored",
    )

    submitted_at = models.DateTimeField(null=True, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    adopted_at = models.DateTimeField(null=True, blank=True)
    effective_at = models.DateTimeField(null=True, blank=True)
    superseded_at = models.DateTimeField(null=True, blank=True)
    retired_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("policy", "-version_number")
        constraints = [
            models.UniqueConstraint(
                fields=["policy", "version_number"],
                name="gov_policy_version_unique",
            ),
            models.CheckConstraint(
                condition=Q(version_number__gte=1),
                name="gov_policy_version_positive",
            ),
            models.CheckConstraint(
                condition=Q(
                    status__in=[
                        "draft",
                        "under_review",
                        "revision_requested",
                        "approved",
                        "active",
                        "rejected",
                        "superseded",
                        "retired",
                    ]
                ),
                name="gov_policy_version_valid_status",
            ),
            models.UniqueConstraint(
                fields=["policy"],
                condition=Q(status="active"),
                name="gov_one_active_policy_version",
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(status="active")
                    | (
                        Q(approved_at__isnull=False)
                        & Q(adopted_at__isnull=False)
                        & Q(effective_at__isnull=False)
                    )
                ),
                name="gov_active_version_has_adoption",
            ),
            models.CheckConstraint(
                condition=(~Q(status="approved") | Q(approved_at__isnull=False)),
                name="gov_approved_version_has_date",
            ),
            models.CheckConstraint(
                condition=(~Q(status="superseded") | Q(superseded_at__isnull=False)),
                name="gov_superseded_version_has_date",
            ),
            models.CheckConstraint(
                condition=(~Q(status="retired") | Q(retired_at__isnull=False)),
                name="gov_retired_version_has_date",
            ),
        ]
        indexes = [
            models.Index(
                fields=["policy", "status"],
                name="gov_version_policy_status_idx",
            ),
        ]

    def clean(self):
        super().clean()

        if self.status == self.Status.ACTIVE and not self.effective_at:
            raise ValidationError(
                {"effective_at": "An active version requires an effective date."}
            )

        if self.status == self.Status.APPROVED and not self.approved_at:
            raise ValidationError(
                {"approved_at": "An approved version requires an approval date."}
            )

    def save(self, *args, **kwargs):
        if self.pk:
            original = (
                type(self)
                .objects.filter(pk=self.pk)
                .values(
                    "policy_id",
                    "version_number",
                    "authored_by_id",
                    "status",
                    "title",
                    "content",
                    "change_summary",
                )
                .first()
            )

            if original:
                identity_fields = (
                    "policy_id",
                    "version_number",
                    "authored_by_id",
                )

                for field in identity_fields:
                    if getattr(self, field) != original[field]:
                        raise ValidationError(
                            f"Policy version {field} cannot be changed."
                        )

                content_fields = (
                    "title",
                    "content",
                    "change_summary",
                )

                if original["status"] != self.Status.DRAFT:
                    if self.status == self.Status.DRAFT:
                        raise ValidationError(
                            "A submitted policy version cannot be reopened as a draft."
                        )

                    for field in content_fields:
                        if getattr(self, field) != original[field]:
                            raise ValidationError(
                                "Submitted policy version content is immutable. "
                                "Create a new version for amendments."
                            )

        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.policy.title} v{self.version_number}"


class GovernanceAssignment(models.Model):
    class Role(models.TextChoices):
        GOVERNANCE_ADMINISTRATOR = (
            "governance_administrator",
            "Governance Administrator",
        )
        POLICY_AUTHOR = "policy_author", "Policy Author"
        POLICY_REVIEWER = "policy_reviewer", "Policy Reviewer"
        POLICY_APPROVER = "policy_approver", "Policy Approver"
        POLICY_ADOPTER = "policy_adopter", "Policy Adopter"
        CONFLICT_OFFICER = "conflict_officer", "Conflict Officer"
        GOVERNANCE_AUDITOR = "governance_auditor", "Governance Auditor"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="governance_assignments",
    )
    role = models.CharField(max_length=32, choices=Role.choices)

    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="governance_appointments_made",
    )
    assigned_at = models.DateTimeField(auto_now_add=True)

    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="governance_appointments_revoked",
    )
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("role", "user__username")
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    role__in=[
                        "governance_administrator",
                        "policy_author",
                        "policy_reviewer",
                        "policy_approver",
                        "policy_adopter",
                        "conflict_officer",
                        "governance_auditor",
                    ]
                ),
                name="gov_assignment_valid_role",
            ),
            models.CheckConstraint(
                condition=(
                    Q(revoked_at__isnull=True, revoked_by__isnull=True)
                    | Q(revoked_at__isnull=False, revoked_by__isnull=False)
                ),
                name="gov_assignment_revocation_pair",
            ),
            models.UniqueConstraint(
                fields=["user", "role"],
                condition=Q(revoked_at__isnull=True),
                name="gov_unique_active_assignment",
            ),
        ]
        indexes = [
            models.Index(
                fields=["role", "revoked_at"],
                name="gov_assignment_role_idx",
            ),
        ]

    @property
    def is_active(self):
        return self.revoked_at is None

    def __str__(self):
        return f"{self.user} - {self.get_role_display()}"


class GovernanceDecision(models.Model):
    class DecisionType(models.TextChoices):
        POLICY_REVIEW = "policy_review", "Policy Review"
        POLICY_APPROVAL = "policy_approval", "Policy Approval"
        POLICY_REJECTION = "policy_rejection", "Policy Rejection"
        POLICY_ADOPTION = "policy_adoption", "Policy Adoption"
        POLICY_RETIREMENT = "policy_retirement", "Policy Retirement"
        GOVERNANCE_RESOLUTION = (
            "governance_resolution",
            "Governance Resolution",
        )
        APPOINTMENT = "appointment", "Appointment"
        OTHER = "other", "Other"

    class Outcome(models.TextChoices):
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        ADOPTED = "adopted", "Adopted"
        RETIRED = "retired", "Retired"
        NOTED = "noted", "Noted"
        DEFERRED = "deferred", "Deferred"

    policy_version = models.ForeignKey(
        GovernancePolicyVersion,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="decisions",
    )

    decision_type = models.CharField(
        max_length=32,
        choices=DecisionType.choices,
    )
    outcome = models.CharField(max_length=16, choices=Outcome.choices)

    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="governance_decisions",
    )

    rationale = models.TextField()
    reference = models.CharField(max_length=64, unique=True)

    decided_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-decided_at",)
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    decision_type__in=[
                        "policy_review",
                        "policy_approval",
                        "policy_rejection",
                        "policy_adoption",
                        "policy_retirement",
                        "governance_resolution",
                        "appointment",
                        "other",
                    ]
                ),
                name="gov_decision_valid_type",
            ),
            models.CheckConstraint(
                condition=Q(
                    outcome__in=[
                        "approved",
                        "rejected",
                        "adopted",
                        "retired",
                        "noted",
                        "deferred",
                    ]
                ),
                name="gov_decision_valid_outcome",
            ),
        ]
        indexes = [
            models.Index(
                fields=["decision_type", "decided_at"],
                name="gov_decision_type_date_idx",
            ),
        ]

    def __str__(self):
        return f"{self.reference} - {self.get_outcome_display()}"


class ConflictOfInterest(models.Model):
    class Status(models.TextChoices):
        DECLARED = "declared", "Declared"
        UNDER_ASSESSMENT = "under_assessment", "Under Assessment"
        ACCEPTED = "accepted", "Accepted"
        MITIGATION_REQUIRED = "mitigation_required", "Mitigation Required"
        RECUSAL_REQUIRED = "recusal_required", "Recusal Required"
        RESOLVED = "resolved", "Resolved"
        DISMISSED = "dismissed", "Dismissed"

    declarant = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="governance_conflicts_declared",
    )

    related_decision = models.ForeignKey(
        GovernanceDecision,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="conflicts",
    )

    related_policy_version = models.ForeignKey(
        GovernancePolicyVersion,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="conflicts",
    )

    description = models.TextField()
    affected_parties = models.TextField(blank=True)
    mitigation_notes = models.TextField(blank=True)

    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.DECLARED,
    )

    assessed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="governance_conflicts_assessed",
    )
    assessed_at = models.DateTimeField(null=True, blank=True)

    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="governance_conflicts_resolved",
    )
    resolved_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    status__in=[
                        "declared",
                        "under_assessment",
                        "accepted",
                        "mitigation_required",
                        "recusal_required",
                        "resolved",
                        "dismissed",
                    ]
                ),
                name="gov_conflict_valid_status",
            ),
            models.CheckConstraint(
                condition=(
                    Q(assessed_at__isnull=True, assessed_by__isnull=True)
                    | Q(assessed_at__isnull=False, assessed_by__isnull=False)
                ),
                name="gov_conflict_assessment_pair",
            ),
            models.CheckConstraint(
                condition=(
                    Q(resolved_at__isnull=True, resolved_by__isnull=True)
                    | Q(resolved_at__isnull=False, resolved_by__isnull=False)
                ),
                name="gov_conflict_resolution_pair",
            ),
        ]
        indexes = [
            models.Index(
                fields=["status", "created_at"],
                name="gov_conflict_status_date_idx",
            ),
        ]

    def __str__(self):
        return f"Conflict #{self.pk} - {self.get_status_display()}"


class GovernanceAuditEvent(models.Model):
    class EventType(models.TextChoices):
        ASSIGNMENT_CREATED = "assignment_created", "Assignment Created"
        ASSIGNMENT_REVOKED = "assignment_revoked", "Assignment Revoked"
        POLICY_CREATED = "policy_created", "Policy Created"
        VERSION_CREATED = "version_created", "Policy Version Created"
        VERSION_SUBMITTED = "version_submitted", "Version Submitted"
        VERSION_APPROVED = "version_approved", "Version Approved"
        VERSION_REJECTED = "version_rejected", "Version Rejected"
        VERSION_ADOPTED = "version_adopted", "Version Adopted"
        VERSION_SUPERSEDED = "version_superseded", "Version Superseded"
        VERSION_RETIRED = "version_retired", "Version Retired"
        CONFLICT_DECLARED = "conflict_declared", "Conflict Declared"
        CONFLICT_ASSESSED = "conflict_assessed", "Conflict Assessed"
        CONFLICT_RESOLVED = "conflict_resolved", "Conflict Resolved"
        OTHER = "other", "Other"

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="governance_audit_events",
    )

    event_type = models.CharField(max_length=32, choices=EventType.choices)
    description = models.TextField()
    metadata = models.JSONField(default=dict, blank=True)

    policy = models.ForeignKey(
        GovernancePolicy,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="audit_events",
    )
    policy_version = models.ForeignKey(
        GovernancePolicyVersion,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="audit_events",
    )
    decision = models.ForeignKey(
        GovernanceDecision,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="audit_events",
    )
    assignment = models.ForeignKey(
        GovernanceAssignment,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="audit_events",
    )
    conflict = models.ForeignKey(
        ConflictOfInterest,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="audit_events",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    event_type__in=[
                        "assignment_created",
                        "assignment_revoked",
                        "policy_created",
                        "version_created",
                        "version_submitted",
                        "version_approved",
                        "version_rejected",
                        "version_adopted",
                        "version_superseded",
                        "version_retired",
                        "conflict_declared",
                        "conflict_assessed",
                        "conflict_resolved",
                        "other",
                    ]
                ),
                name="gov_audit_valid_event",
            ),
        ]
        indexes = [
            models.Index(
                fields=["event_type", "created_at"],
                name="gov_audit_event_date_idx",
            ),
        ]

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("Governance audit events are immutable.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Governance audit events cannot be deleted.")

    def __str__(self):
        return f"{self.get_event_type_display()} - {self.created_at}"
