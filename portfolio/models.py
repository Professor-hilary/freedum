from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from organizations.models import Organization
from profiles.models import Profile
from taxonomy.models import EditorialDivision


class Project(models.Model):
    class Status(models.TextChoices):
        PROPOSED = "proposed", "Proposed"
        ACTIVE = "active", "Active"
        ON_HOLD = "on_hold", "On hold"
        COMPLETED = "completed", "Completed"
        DISCONTINUED = "discontinued", "Discontinued"

    class Visibility(models.TextChoices):
        PRIVATE = "private", "Private"
        ORGANIZATION = "organization", "Organization only"
        PUBLIC = "public", "Public"

    creator = models.ForeignKey(
        Profile,
        on_delete=models.PROTECT,
        related_name="created_projects",
    )
    organization = models.ForeignKey(
        Organization,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="projects",
    )
    division = models.ForeignKey(
        EditorialDivision,
        on_delete=models.PROTECT,
        related_name="projects",
    )

    title = models.CharField(max_length=240)
    slug = models.SlugField(max_length=180, unique=True)
    summary = models.TextField(blank=True)
    description = models.TextField(blank=True)

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PROPOSED,
    )
    visibility = models.CharField(
        max_length=20,
        choices=Visibility.choices,
        default=Visibility.PRIVATE,
    )

    published_at = models.DateTimeField(null=True, blank=True)
    published_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="published_projects",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "title"]
        indexes = [
            models.Index(
                fields=["status", "visibility", "-created_at"],
                name="port_project_state_idx",
            ),
            models.Index(
                fields=["division", "visibility"],
                name="port_project_div_vis_idx",
            ),
            models.Index(
                fields=["organization", "visibility"],
                name="port_project_org_vis_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    status__in=[
                        "proposed",
                        "active",
                        "on_hold",
                        "completed",
                        "discontinued",
                    ]
                ),
                name="port_project_valid_status",
            ),
            models.CheckConstraint(
                condition=Q(
                    visibility__in=[
                        "private",
                        "organization",
                        "public",
                    ]
                ),
                name="port_project_valid_visibility",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        visibility="public",
                        published_at__isnull=False,
                        published_by__isnull=False,
                    )
                    | Q(
                        visibility__in=["private", "organization"],
                        published_at__isnull=True,
                        published_by__isnull=True,
                    )
                ),
                name="port_project_publication_state",
            ),
            models.CheckConstraint(
                condition=(
                    Q(visibility="organization", organization__isnull=False)
                    | Q(visibility__in=["private", "public"])
                ),
                name="port_project_org_visibility",
            ),
        ]

    def clean(self):
        super().clean()

        if self.visibility == self.Visibility.ORGANIZATION and not self.organization_id:
            raise ValidationError(
                {
                    "organization": (
                        "Organization-only projects must belong to an organization."
                    )
                }
            )

    def __str__(self):
        return self.title


class ProjectMembership(models.Model):
    class Role(models.TextChoices):
        OWNER = "owner", "Owner"
        MANAGER = "manager", "Manager"
        EDITOR = "editor", "Editor"
        CONTRIBUTOR = "contributor", "Contributor"
        VIEWER = "viewer", "Viewer"

    class Status(models.TextChoices):
        INVITED = "invited", "Invited"
        ACTIVE = "active", "Active"
        SUSPENDED = "suspended", "Suspended"
        REMOVED = "removed", "Removed"

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="memberships",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="project_memberships",
    )

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.CONTRIBUTOR,
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.INVITED,
    )

    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="project_invitations_sent",
    )
    joined_at = models.DateTimeField(null=True, blank=True)

    removed_at = models.DateTimeField(null=True, blank=True)
    removed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="removed_project_memberships",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["project", "user__username"]
        constraints = [
            models.UniqueConstraint(
                fields=["project", "user"],
                name="port_unique_project_member",
            ),
            models.CheckConstraint(
                condition=Q(
                    role__in=[
                        "owner",
                        "manager",
                        "editor",
                        "contributor",
                        "viewer",
                    ]
                ),
                name="port_membership_valid_role",
            ),
            models.CheckConstraint(
                condition=(
                    Q(status="invited", joined_at__isnull=True)
                    | Q(
                        status__in=["active", "suspended"],
                        joined_at__isnull=False,
                    )
                    | Q(status="removed")
                ),
                name="port_membership_joined_state",
            ),
            models.CheckConstraint(
                condition=Q(
                    status__in=[
                        "invited",
                        "active",
                        "suspended",
                        "removed",
                    ]
                ),
                name="port_membership_valid_status",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        status="removed",
                        removed_at__isnull=False,
                        removed_by__isnull=False,
                    )
                    | Q(
                        status__in=[
                            "invited",
                            "active",
                            "suspended",
                        ],
                        removed_at__isnull=True,
                        removed_by__isnull=True,
                    )
                ),
                name="port_membership_removal_state",
            ),
        ]
        indexes = [
            models.Index(
                fields=["project", "status"],
                name="port_member_project_idx",
            ),
            models.Index(
                fields=["user", "status"],
                name="port_member_user_idx",
            ),
        ]

    def __str__(self):
        return f"{self.user} — {self.project.title} ({self.get_role_display()})"


class ProjectUpdate(models.Model):
    class Visibility(models.TextChoices):
        PROJECT = "project", "Project members"
        PUBLIC = "public", "Public"

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="updates",
    )
    author = models.ForeignKey(
        Profile,
        on_delete=models.PROTECT,
        related_name="project_updates",
    )

    title = models.CharField(max_length=200)
    body = models.TextField()

    visibility = models.CharField(
        max_length=20,
        choices=Visibility.choices,
        default=Visibility.PROJECT,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["project", "visibility", "-created_at"],
                name="port_update_project_vis_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(visibility__in=["project", "public"]),
                name="port_update_valid_visibility",
            ),
        ]

    def clean(self):
        super().clean()

        if (
            self.visibility == self.Visibility.PUBLIC
            and self.project_id
            and self.project.visibility != Project.Visibility.PUBLIC
        ):
            raise ValidationError(
                {
                    "visibility": (
                        "A public update requires its parent project to be public."
                    )
                }
            )

    def __str__(self):
        return f"{self.project.title} - {self.title}"


class ProjectMilestone(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        IN_PROGRESS = "in_progress", "In progress"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="milestones",
    )
    created_by = models.ForeignKey(
        Profile,
        on_delete=models.PROTECT,
        related_name="created_project_milestones",
    )

    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )

    due_date = models.DateField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="completed_project_milestones",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["due_date", "created_at"]
        indexes = [
            models.Index(
                fields=["project", "status", "due_date"],
                name="port_milestone_project_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    status__in=[
                        "pending",
                        "in_progress",
                        "completed",
                        "cancelled",
                    ]
                ),
                name="port_milestone_valid_status",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        status="completed",
                        completed_at__isnull=False,
                        completed_by__isnull=False,
                    )
                    | Q(
                        status__in=["pending", "in_progress", "cancelled"],
                        completed_at__isnull=True,
                        completed_by__isnull=True,
                    )
                ),
                name="port_milestone_completion_state",
            ),
        ]

    def __str__(self):
        return f"{self.project.title} - {self.title}"
