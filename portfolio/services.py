from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from organizations.models import Membership, Organization
from profiles.models import Profile
from taxonomy.models import EditorialDivision

from .models import (
    Project,
    ProjectMembership,
    ProjectMilestone,
    ProjectUpdate,
)


ORGANIZATION_PROJECT_CREATOR_ROLES = [
    Membership.Role.OWNER,
    Membership.Role.ADMINISTRATOR,
    Membership.Role.EDITOR,
]


def _require_authenticated_actor(actor):
    if not actor or not actor.is_authenticated or not actor.is_active:
        raise ValidationError("An active authenticated account is required.")


def _get_actor_profile(actor):
    try:
        return Profile.objects.get(user=actor)
    except Profile.DoesNotExist:
        raise ValidationError("The account must have a contributor profile.")


@transaction.atomic
def create_project(
    *,
    actor,
    title,
    slug,
    division,
    organization=None,
    summary="",
    description="",
):
    _require_authenticated_actor(actor)

    if not isinstance(division, EditorialDivision):
        raise ValidationError("A valid editorial division is required.")

    if not division.is_active:
        raise ValidationError("The selected division is inactive.")

    if organization is not None:
        if not isinstance(organization, Organization):
            raise ValidationError("A valid organization is required.")

        organization = Organization.objects.select_for_update().get(pk=organization.pk)

        authorized = Membership.objects.filter(
            organization=organization,
            user=actor,
            status=Membership.Status.ACTIVE,
            role__in=ORGANIZATION_PROJECT_CREATOR_ROLES,
        ).exists()

        if not authorized:
            raise ValidationError(
                "You are not authorized to create projects " "for this organization."
            )

    profile = _get_actor_profile(actor)

    project = Project(
        creator=profile,
        organization=organization,
        division=division,
        title=title,
        slug=slug,
        summary=summary,
        description=description,
        status=Project.Status.PROPOSED,
        visibility=Project.Visibility.PRIVATE,
    )
    project.full_clean()
    project.save()

    ProjectMembership.objects.create(
        project=project,
        user=actor,
        role=ProjectMembership.Role.OWNER,
        status=ProjectMembership.Status.ACTIVE,
        joined_at=timezone.now(),
    )

    return project


@transaction.atomic
def invite_project_member(
    *,
    project,
    actor,
    user,
    role=ProjectMembership.Role.CONTRIBUTOR,
):
    _require_authenticated_actor(actor)

    if not isinstance(project, Project):
        raise ValidationError("A valid project is required.")

    if not user or not user.is_authenticated or not user.is_active:
        raise ValidationError("The invited account must be active.")

    project = Project.objects.select_for_update().get(pk=project.pk)

    inviter_role = _require_project_manager(
        project=project,
        actor=actor,
    )

    allowed_roles = {
        ProjectMembership.Role.EDITOR,
        ProjectMembership.Role.CONTRIBUTOR,
        ProjectMembership.Role.VIEWER,
    }

    if inviter_role == ProjectMembership.Role.OWNER:
        allowed_roles.add(ProjectMembership.Role.MANAGER)

    if role not in allowed_roles:
        raise ValidationError("You are not authorized to assign this project role.")

    if actor.pk == user.pk:
        raise ValidationError("You cannot invite yourself.")

    membership = (
        ProjectMembership.objects.select_for_update()
        .filter(project=project, user=user)
        .first()
    )

    if membership is not None:
        if membership.status != ProjectMembership.Status.REMOVED:
            raise ValidationError("This account already has a project membership.")

        membership.role = role
        membership.status = ProjectMembership.Status.INVITED
        membership.invited_by = actor
        membership.joined_at = None
        membership.removed_at = None
        membership.removed_by = None
        membership.full_clean()
        membership.save()

        return membership

    membership = ProjectMembership(
        project=project,
        user=user,
        role=role,
        status=ProjectMembership.Status.INVITED,
        invited_by=actor,
    )
    membership.full_clean()
    membership.save()

    return membership


@transaction.atomic
def accept_project_invitation(*, project, actor):
    _require_authenticated_actor(actor)

    if not isinstance(project, Project):
        raise ValidationError("A valid project is required.")

    project = Project.objects.select_for_update().get(pk=project.pk)

    membership = (
        ProjectMembership.objects.select_for_update()
        .filter(
            project=project,
            user=actor,
        )
        .first()
    )

    if membership is None:
        raise ValidationError("You do not have an invitation to this project.")

    if membership.status != ProjectMembership.Status.INVITED:
        raise ValidationError("Only pending project invitations can be accepted.")

    membership.status = ProjectMembership.Status.ACTIVE
    membership.joined_at = timezone.now()

    membership.full_clean()
    membership.save(
        update_fields=[
            "status",
            "joined_at",
            "updated_at",
        ]
    )

    return membership


def _require_project_manager(*, project, actor):
    if _is_project_creator(project, actor):
        return ProjectMembership.Role.OWNER

    membership = ProjectMembership.objects.filter(
        project=project,
        user=actor,
        status=ProjectMembership.Status.ACTIVE,
        role__in=[
            ProjectMembership.Role.OWNER,
            ProjectMembership.Role.MANAGER,
        ],
    ).first()

    if membership is None:
        raise ValidationError(
            "You do not have permission to manage this project's members."
        )

    return membership.role


def _is_active_account(actor):
    return bool(
        actor
        and getattr(actor, "is_authenticated", False)
        and getattr(actor, "is_active", False)
    )


def _is_project_creator(project, actor):
    return bool(_is_active_account(actor) and project.creator.user_id == actor.pk)


def _get_active_project_membership(project, actor):
    if not _is_active_account(actor):
        return None

    return ProjectMembership.objects.filter(
        project=project,
        user=actor,
        status=ProjectMembership.Status.ACTIVE,
    ).first()


def _is_active_organization_member(project, actor):
    if not _is_active_account(actor) or project.organization_id is None:
        return False

    return Membership.objects.filter(
        organization_id=project.organization_id,
        user=actor,
        status=Membership.Status.ACTIVE,
    ).exists()


def can_view_project(*, project, actor=None):
    """
    Determine whether an account may view a project.

    Public projects are visible without authentication.
    Private projects are visible to their creator and active project members.
    Organization-only projects are visible to their creator,
    active project members and active organization members.
    """
    if project.visibility == Project.Visibility.PUBLIC:
        return True

    if _is_project_creator(project, actor):
        return True

    if _get_active_project_membership(project, actor):
        return True

    if project.visibility == Project.Visibility.ORGANIZATION:
        return _is_active_organization_member(project, actor)

    return False


def can_edit_project(*, project, actor):
    """
    Determine whether an account may edit project-level information.

    Contributors and viewers do not receive project-level editing authority.
    """
    if _is_project_creator(project, actor):
        return True

    membership = _get_active_project_membership(project, actor)

    return bool(
        membership
        and membership.role
        in {
            ProjectMembership.Role.OWNER,
            ProjectMembership.Role.MANAGER,
            ProjectMembership.Role.EDITOR,
        }
    )


def can_manage_project(*, project, actor):
    """
    Determine whether an account may administer project membership.
    """
    if _is_project_creator(project, actor):
        return True

    membership = _get_active_project_membership(project, actor)

    return bool(
        membership
        and membership.role
        in {
            ProjectMembership.Role.OWNER,
            ProjectMembership.Role.MANAGER,
        }
    )


def require_project_view_access(*, project, actor=None):
    if not can_view_project(project=project, actor=actor):
        raise ValidationError("You do not have permission to view this project.")


def require_project_edit_access(*, project, actor):
    if not can_edit_project(project=project, actor=actor):
        raise ValidationError("You do not have permission to edit this project.")


def require_project_management_access(*, project, actor):
    if not can_manage_project(project=project, actor=actor):
        raise ValidationError("You do not have permission to manage this project.")


@transaction.atomic
def suspend_project_member(*, project, actor, user):
    _require_authenticated_actor(actor)

    if not isinstance(project, Project):
        raise ValidationError("A valid project is required.")

    if not user or not getattr(user, "is_authenticated", False):
        raise ValidationError("A valid member account is required.")

    project = Project.objects.select_for_update().get(pk=project.pk)

    actor_role = _require_project_manager(
        project=project,
        actor=actor,
    )

    if actor.pk == user.pk:
        raise ValidationError("You cannot suspend your own membership.")

    target = (
        ProjectMembership.objects.select_for_update()
        .filter(project=project, user=user)
        .first()
    )

    if target is None:
        raise ValidationError("This account is not a project member.")

    if target.status != ProjectMembership.Status.ACTIVE:
        raise ValidationError("Only active project members can be suspended.")

    if actor_role == ProjectMembership.Role.MANAGER:
        if target.role in {
            ProjectMembership.Role.OWNER,
            ProjectMembership.Role.MANAGER,
        }:
            raise ValidationError("Managers cannot suspend owners or other managers.")

    if target.role == ProjectMembership.Role.OWNER:
        active_owner_count = ProjectMembership.objects.filter(
            project=project,
            role=ProjectMembership.Role.OWNER,
            status=ProjectMembership.Status.ACTIVE,
        ).count()

        if active_owner_count <= 1:
            raise ValidationError("A project must retain at least one active owner.")

    target.status = ProjectMembership.Status.SUSPENDED
    target.full_clean()
    target.save(update_fields=["status", "updated_at"])

    return target


@transaction.atomic
def reactivate_project_member(*, project, actor, user):
    _require_authenticated_actor(actor)

    if not isinstance(project, Project):
        raise ValidationError("A valid project is required.")

    if not user or not getattr(user, "is_authenticated", False):
        raise ValidationError("A valid member account is required.")

    if not user.is_active:
        raise ValidationError("Inactive accounts cannot be reactivated.")

    project = Project.objects.select_for_update().get(pk=project.pk)

    actor_role = _require_project_manager(
        project=project,
        actor=actor,
    )

    membership = (
        ProjectMembership.objects.select_for_update()
        .filter(project=project, user=user)
        .first()
    )

    if membership is None:
        raise ValidationError("This account has no project membership.")

    if membership.status != ProjectMembership.Status.SUSPENDED:
        raise ValidationError("Only suspended project memberships can be reactivated.")

    if actor_role == ProjectMembership.Role.MANAGER:
        if membership.role in {
            ProjectMembership.Role.OWNER,
            ProjectMembership.Role.MANAGER,
        }:
            raise ValidationError(
                "Managers cannot reactivate owners or other managers."
            )

    membership.status = ProjectMembership.Status.ACTIVE
    membership.full_clean()
    membership.save(update_fields=["status", "updated_at"])

    return membership


@transaction.atomic
def remove_project_member(*, project, actor, user):
    _require_authenticated_actor(actor)

    if not isinstance(project, Project):
        raise ValidationError("A valid project is required.")

    if not user or not getattr(user, "is_authenticated", False):
        raise ValidationError("A valid member account is required.")

    project = Project.objects.select_for_update().get(pk=project.pk)

    actor_role = _require_project_manager(
        project=project,
        actor=actor,
    )

    if actor.pk == user.pk:
        raise ValidationError("You cannot remove your own membership.")

    membership = (
        ProjectMembership.objects.select_for_update()
        .filter(project=project, user=user)
        .first()
    )

    if membership is None:
        raise ValidationError("This account is not a project member.")

    if membership.status not in {
        ProjectMembership.Status.ACTIVE,
        ProjectMembership.Status.SUSPENDED,
        ProjectMembership.Status.INVITED,
    }:
        raise ValidationError("This membership has already been removed.")

    if actor_role == ProjectMembership.Role.MANAGER:
        if membership.role in {
            ProjectMembership.Role.OWNER,
            ProjectMembership.Role.MANAGER,
        }:
            raise ValidationError("Managers cannot remove owners or other managers.")

    if (
        membership.role == ProjectMembership.Role.OWNER
        and membership.status == ProjectMembership.Status.ACTIVE
    ):
        active_owner_count = ProjectMembership.objects.filter(
            project=project,
            role=ProjectMembership.Role.OWNER,
            status=ProjectMembership.Status.ACTIVE,
        ).count()

        if active_owner_count <= 1:
            raise ValidationError("A project must retain at least one active owner.")

    membership.status = ProjectMembership.Status.REMOVED
    membership.removed_at = timezone.now()
    membership.removed_by = actor

    membership.full_clean()
    membership.save(
        update_fields=[
            "status",
            "removed_at",
            "removed_by",
            "updated_at",
        ]
    )

    return membership


@transaction.atomic
def publish_project(*, project, actor):
    """
    Explicitly publish a project to public visibility.
    """
    _require_authenticated_actor(actor)

    if not isinstance(project, Project):
        raise ValidationError("A valid project is required.")

    project = Project.objects.select_for_update().get(pk=project.pk)

    require_project_management_access(
        project=project,
        actor=actor,
    )

    if project.visibility == Project.Visibility.PUBLIC:
        raise ValidationError("This project is already public.")

    if not project.division.is_active:
        raise ValidationError(
            "Projects cannot be published under an inactive editorial division."
        )

    project.visibility = Project.Visibility.PUBLIC
    project.published_at = timezone.now()
    project.published_by = actor

    project.full_clean()
    project.save(
        update_fields=[
            "visibility",
            "published_at",
            "published_by",
            "updated_at",
        ]
    )

    return project


@transaction.atomic
def set_project_visibility(*, project, actor, visibility):
    """
    Change a project to a non-public visibility.

    Making a project public must go through publish_project().
    """
    _require_authenticated_actor(actor)

    if not isinstance(project, Project):
        raise ValidationError("A valid project is required.")

    if visibility not in {
        Project.Visibility.PRIVATE,
        Project.Visibility.ORGANIZATION,
    }:
        raise ValidationError(
            "Use publish_project() to make a project publicly visible."
        )

    project = Project.objects.select_for_update().get(pk=project.pk)

    require_project_management_access(
        project=project,
        actor=actor,
    )

    if (
        visibility == Project.Visibility.ORGANIZATION
        and project.organization_id is None
    ):
        raise ValidationError("Organization-only visibility requires an organization.")

    if project.visibility == visibility:
        return project

    was_public = project.visibility == Project.Visibility.PUBLIC

    project.visibility = visibility
    project.published_at = None
    project.published_by = None

    project.full_clean()
    project.save(
        update_fields=[
            "visibility",
            "published_at",
            "published_by",
            "updated_at",
        ]
    )

    if was_public:
        ProjectUpdate.objects.filter(
            project=project,
            visibility=ProjectUpdate.Visibility.PUBLIC,
        ).update(
            visibility=ProjectUpdate.Visibility.PROJECT,
        )

    return project


def _require_project_update_authority(*, project, actor, public=False):
    """
    Contributors can publish project-only updates.
    Public updates require editor-level authority.
    """
    _require_authenticated_actor(actor)

    if _is_project_creator(project, actor):
        return

    membership = _get_active_project_membership(project, actor)

    if membership is None:
        raise ValidationError("You do not have permission to post project updates.")

    allowed_roles = {
        ProjectMembership.Role.OWNER,
        ProjectMembership.Role.MANAGER,
        ProjectMembership.Role.EDITOR,
    }

    if not public:
        allowed_roles.add(ProjectMembership.Role.CONTRIBUTOR)

    if membership.role not in allowed_roles:
        raise ValidationError("Your project role does not permit this action.")


@transaction.atomic
def create_project_update(
    *,
    project,
    actor,
    title,
    body,
    visibility=ProjectUpdate.Visibility.PROJECT,
):
    _require_authenticated_actor(actor)

    if not isinstance(project, Project):
        raise ValidationError("A valid project is required.")

    project = Project.objects.select_for_update().get(pk=project.pk)

    if visibility not in ProjectUpdate.Visibility.values:
        raise ValidationError("Invalid project update visibility.")

    is_public = visibility == ProjectUpdate.Visibility.PUBLIC

    _require_project_update_authority(
        project=project,
        actor=actor,
        public=is_public,
    )

    if is_public and project.visibility != Project.Visibility.PUBLIC:
        raise ValidationError("A public update requires a public project.")

    update = ProjectUpdate(
        project=project,
        author=_get_actor_profile(actor),
        title=title,
        body=body,
        visibility=visibility,
    )
    update.full_clean()
    update.save()

    return update


@transaction.atomic
def edit_project_update(
    *,
    update,
    actor,
    title,
    body,
    visibility,
):
    _require_authenticated_actor(actor)

    if not isinstance(update, ProjectUpdate):
        raise ValidationError("A valid project update is required.")

    project = Project.objects.select_for_update().get(pk=update.project_id)
    update = ProjectUpdate.objects.select_for_update().get(pk=update.pk)

    is_author = update.author.user_id == actor.pk
    is_manager = can_manage_project(project=project, actor=actor)

    if not is_author and not is_manager:
        raise ValidationError("You cannot edit this project update.")

    if visibility not in ProjectUpdate.Visibility.values:
        raise ValidationError("Invalid project update visibility.")

    if visibility == ProjectUpdate.Visibility.PUBLIC:
        _require_project_update_authority(
            project=project,
            actor=actor,
            public=True,
        )

        if project.visibility != Project.Visibility.PUBLIC:
            raise ValidationError("A public update requires a public project.")

    update.title = title
    update.body = body
    update.visibility = visibility

    update.full_clean()
    update.save(update_fields=["title", "body", "visibility", "updated_at"])

    return update


@transaction.atomic
def delete_project_update(*, update, actor):
    _require_authenticated_actor(actor)

    if not isinstance(update, ProjectUpdate):
        raise ValidationError("A valid project update is required.")

    project = Project.objects.select_for_update().get(pk=update.project_id)

    if not can_manage_project(project=project, actor=actor):
        raise ValidationError("Only project managers can delete updates.")

    update.delete()


def can_view_project_update(*, update, actor=None):
    if update.visibility == ProjectUpdate.Visibility.PUBLIC:
        return (
            update.project.visibility == Project.Visibility.PUBLIC
            and can_view_project(
                project=update.project,
                actor=actor,
            )
        )

    return can_view_project(
        project=update.project,
        actor=actor,
    )


def require_project_update_view_access(*, update, actor=None):
    if not can_view_project_update(update=update, actor=actor):
        raise ValidationError("You do not have permission to view this update.")


def _require_project_milestone_editor(*, project, actor):
    _require_authenticated_actor(actor)

    if _is_project_creator(project, actor):
        return

    membership = _get_active_project_membership(project, actor)

    if membership is None or membership.role not in {
        ProjectMembership.Role.OWNER,
        ProjectMembership.Role.MANAGER,
        ProjectMembership.Role.EDITOR,
    }:
        raise ValidationError("You cannot manage this project's milestones.")


@transaction.atomic
def create_project_milestone(
    *,
    project,
    actor,
    title,
    description="",
    due_date=None,
):
    _require_authenticated_actor(actor)

    if not isinstance(project, Project):
        raise ValidationError("A valid project is required.")

    project = Project.objects.select_for_update().get(pk=project.pk)

    _require_project_milestone_editor(
        project=project,
        actor=actor,
    )

    milestone = ProjectMilestone(
        project=project,
        created_by=_get_actor_profile(actor),
        title=title,
        description=description,
        due_date=due_date,
    )
    milestone.full_clean()
    milestone.save()

    return milestone


@transaction.atomic
def edit_project_milestone(
    *,
    milestone,
    actor,
    title,
    description="",
    due_date=None,
):
    _require_authenticated_actor(actor)

    if not isinstance(milestone, ProjectMilestone):
        raise ValidationError("A valid project milestone is required.")

    project = Project.objects.select_for_update().get(pk=milestone.project_id)
    milestone = ProjectMilestone.objects.select_for_update().get(pk=milestone.pk)

    _require_project_milestone_editor(
        project=project,
        actor=actor,
    )

    if milestone.status == ProjectMilestone.Status.COMPLETED:
        raise ValidationError("Reopen a completed milestone before editing it.")

    milestone.title = title
    milestone.description = description
    milestone.due_date = due_date

    milestone.full_clean()
    milestone.save(update_fields=["title", "description", "due_date", "updated_at"])

    return milestone


@transaction.atomic
def complete_project_milestone(*, milestone, actor):
    _require_authenticated_actor(actor)

    if not isinstance(milestone, ProjectMilestone):
        raise ValidationError("A valid project milestone is required.")

    project = Project.objects.select_for_update().get(pk=milestone.project_id)
    milestone = ProjectMilestone.objects.select_for_update().get(pk=milestone.pk)

    _require_project_milestone_editor(
        project=project,
        actor=actor,
    )

    if milestone.status not in {
        ProjectMilestone.Status.PENDING,
        ProjectMilestone.Status.IN_PROGRESS,
    }:
        raise ValidationError(
            "Only pending or in-progress milestones can be completed."
        )

    milestone.status = ProjectMilestone.Status.COMPLETED
    milestone.completed_at = timezone.now()
    milestone.completed_by = actor

    milestone.full_clean()
    milestone.save(
        update_fields=[
            "status",
            "completed_at",
            "completed_by",
            "updated_at",
        ]
    )

    return milestone


@transaction.atomic
def reopen_project_milestone(
    *,
    milestone,
    actor,
    status=ProjectMilestone.Status.PENDING,
):
    _require_authenticated_actor(actor)

    if not isinstance(milestone, ProjectMilestone):
        raise ValidationError("A valid project milestone is required.")

    if status not in {
        ProjectMilestone.Status.PENDING,
        ProjectMilestone.Status.IN_PROGRESS,
    }:
        raise ValidationError("A reopened milestone must be pending or in progress.")

    project = Project.objects.select_for_update().get(pk=milestone.project_id)
    milestone = ProjectMilestone.objects.select_for_update().get(pk=milestone.pk)

    _require_project_milestone_editor(
        project=project,
        actor=actor,
    )

    if milestone.status != ProjectMilestone.Status.COMPLETED:
        raise ValidationError("Only completed milestones can be reopened.")

    milestone.status = status
    milestone.completed_at = None
    milestone.completed_by = None

    milestone.full_clean()
    milestone.save(
        update_fields=[
            "status",
            "completed_at",
            "completed_by",
            "updated_at",
        ]
    )

    return milestone


@transaction.atomic
def cancel_project_milestone(*, milestone, actor):
    _require_authenticated_actor(actor)

    if not isinstance(milestone, ProjectMilestone):
        raise ValidationError("A valid project milestone is required.")

    project = Project.objects.select_for_update().get(pk=milestone.project_id)
    milestone = ProjectMilestone.objects.select_for_update().get(pk=milestone.pk)

    if not can_manage_project(project=project, actor=actor):
        raise ValidationError("Only project managers can cancel milestones.")

    if milestone.status in {
        ProjectMilestone.Status.COMPLETED,
        ProjectMilestone.Status.CANCELLED,
    }:
        raise ValidationError("This milestone cannot be cancelled.")

    milestone.status = ProjectMilestone.Status.CANCELLED
    milestone.full_clean()
    milestone.save(update_fields=["status", "updated_at"])

    return milestone


@transaction.atomic
def delete_project_milestone(*, milestone, actor):
    _require_authenticated_actor(actor)

    if not isinstance(milestone, ProjectMilestone):
        raise ValidationError("A valid project milestone is required.")

    project = Project.objects.select_for_update().get(pk=milestone.project_id)

    if not can_manage_project(project=project, actor=actor):
        raise ValidationError("Only project managers can delete milestones.")

    milestone.delete()
