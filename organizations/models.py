from django.conf import settings
from django.db import models


class Organization(models.Model):

    class OrganizationType(models.TextChoices):
        COMPANY = "company", "Company"
        RESEARCH_INSTITUTION = "research_institution", "Research Institution"
        EDUCATIONAL_INSTITUTION = "educational_institution", "Educational Institution"
        NON_PROFIT = "non_profit", "Non-profit"
        GOVERNMENT = "government", "Government Institution"
        PROFESSIONAL_BODY = "professional_body", "Professional Body"
        ENGINEERING_TEAM = "engineering_team", "Engineering Team"
        OTHER = "other", "Other"

    class VerificationStatus(models.TextChoices):
        UNVERIFIED = "unverified", "Unverified"
        PENDING = "pending", "Pending Verification"
        VERIFIED = "verified", "Verified"
        REJECTED = "rejected", "Rejected"

    name = models.CharField(max_length=180)
    slug = models.SlugField(max_length=200, unique=True)

    organization_type = models.CharField(
        max_length=40,
        choices=OrganizationType.choices,
        default=OrganizationType.OTHER,
    )

    description = models.TextField(blank=True)
    website = models.URLField(max_length=300, blank=True)
    location = models.CharField(max_length=180, blank=True)

    is_public = models.BooleanField(
        default=False,
        help_text="Allow this organization to appear in Freedum's public directory.",
    )

    verification_status = models.CharField(
        max_length=20,
        choices=VerificationStatus.choices,
        default=VerificationStatus.UNVERIFIED,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_organizations",
    )

    class Meta:
        ordering = ["name"]
        indexes = [
            models.Index(
                fields=["verification_status", "name"],
                name="org_verify_name_idx",
            ),
        ]

    def __str__(self):
        return self.name


class Membership(models.Model):

    class Role(models.TextChoices):
        OWNER = "owner", "Owner"
        ADMINISTRATOR = "administrator", "Administrator"
        EDITOR = "editor", "Editor"
        MEMBER = "member", "Member"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACTIVE = "active", "Active"
        SUSPENDED = "suspended", "Suspended"
        REMOVED = "removed", "Removed"

    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="memberships",
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="organization_memberships",
    )

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.MEMBER,
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )

    joined_at = models.DateTimeField(null=True, blank=True)
    removed_at = models.DateTimeField(null=True, blank=True)

    removed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="removed_organization_memberships",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["organization__name", "user__username"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "user"],
                name="uniq_org_user_membership",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    role__in=[
                        "owner",
                        "administrator",
                        "editor",
                        "member",
                    ]
                ),
                name="membership_valid_role",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    status__in=[
                        "pending",
                        "active",
                        "suspended",
                        "removed",
                    ]
                ),
                name="membership_valid_status",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        status="removed",
                        removed_at__isnull=False,
                    )
                    | (~models.Q(status="removed") & models.Q(removed_at__isnull=True))
                ),
                name="membership_removal_timestamp",
            ),
        ]
        indexes = [
            models.Index(
                fields=["organization", "status"],
                name="org_membership_status_idx",
            ),
            models.Index(
                fields=["user", "status"],
                name="user_org_status_idx",
            ),
        ]

    def __str__(self):
        return f"{self.user} u2014 {self.organization} ({self.role})"


class OrganizationVerificationEvent(models.Model):
    organization = models.ForeignKey(
        Organization,
        on_delete=models.PROTECT,
        related_name="verification_events",
    )

    previous_status = models.CharField(
        max_length=20,
        choices=Organization.VerificationStatus.choices,
    )

    new_status = models.CharField(
        max_length=20,
        choices=Organization.VerificationStatus.choices,
    )

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="organization_verification_events",
    )

    notes = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["organization", "-created_at"],
                name="org_verify_event_idx",
            ),
        ]

    def __str__(self):
        return (
            f"{self.organization.name} u2014 "
            f"{self.get_previous_status_display()} to "
            f"{self.get_new_status_display()}"
        )
