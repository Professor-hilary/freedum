from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from organizations.models import Membership
from portfolio.models import Project
from portfolio.services import can_view_project
from profiles.models import Profile
from publishing.models import Article

from .models import (
    Bookmark,
    Comment,
    Follow,
    Notification,
    Reaction,
)


DELETED_COMMENT_TEXT = "[This comment has been deleted.]"


# ---------------------------------------------------------------------
# Shared authorization and validation
# ---------------------------------------------------------------------


def _require_actor(actor):
    if (
        actor is None
        or not getattr(actor, "is_authenticated", False)
        or not getattr(actor, "is_active", False)
    ):
        raise PermissionDenied("An active authenticated account is required.")

    return actor


def _require_text(value, field="body"):
    if not isinstance(value, str) or not value.strip():
        raise ValidationError({field: "This field cannot be empty."})

    return value.strip()


def _get_actor_profile(actor):
    _require_actor(actor)

    try:
        return Profile.objects.get(user=actor)
    except Profile.DoesNotExist:
        raise PermissionDenied("Your account does not have a contributor profile.")


def _require_content_access(*, actor, article=None, project=None):
    _require_actor(actor)

    if (article is None) == (project is None):
        raise ValidationError("Supply exactly one article or project.")

    if article is not None:
        if article.status != Article.Status.PUBLISHED:
            raise PermissionDenied(
                "Community interactions are available only on published articles."
            )
        return article

    if not can_view_project(project=project, actor=actor):
        raise PermissionDenied("You do not have permission to access this project.")

    return project


def _resolve_target(*, article=None, project=None):
    if (article is None) == (project is None):
        raise ValidationError("Supply exactly one article or project.")

    return {"article": article, "project": project}


# ---------------------------------------------------------------------
# Notifications
# ---------------------------------------------------------------------


def create_notification(
    *,
    recipient,
    event_type,
    actor=None,
    article=None,
    project=None,
    comment=None,
    profile=None,
    organization=None,
):
    """
    Create one notification.

    The model's database constraints enforce event/target consistency.
    Self-notifications are deliberately suppressed.
    """
    if recipient is None:
        return None

    if actor is not None and recipient.pk == actor.pk:
        return None

    targets = {
        "article": article,
        "project": project,
        "comment": comment,
        "profile": profile,
        "organization": organization,
    }

    if sum(value is not None for value in targets.values()) != 1:
        raise ValidationError("A notification must have exactly one target.")

    return Notification.objects.create(
        recipient=recipient,
        actor=actor,
        event_type=event_type,
        **targets,
    )


def get_notifications(*, actor, unread_only=False):
    _require_actor(actor)

    queryset = Notification.objects.filter(
        recipient=actor,
    ).select_related(
        "actor",
        "article",
        "project",
        "comment",
        "profile",
        "organization",
    )

    if unread_only:
        queryset = queryset.filter(read_at__isnull=True)

    return queryset


@transaction.atomic
def mark_notification_read(*, actor, notification):
    _require_actor(actor)

    notification = (
        Notification.objects.select_for_update()
        .filter(
            pk=notification.pk,
            recipient=actor,
        )
        .first()
    )

    if notification is None:
        raise PermissionDenied("You cannot modify another user's notification.")

    if notification.read_at is None:
        notification.read_at = timezone.now()
        notification.save(update_fields=["read_at"])

    return notification


@transaction.atomic
def mark_all_notifications_read(*, actor):
    _require_actor(actor)

    return Notification.objects.filter(
        recipient=actor,
        read_at__isnull=True,
    ).update(read_at=timezone.now())


# ---------------------------------------------------------------------
# Comments
# ---------------------------------------------------------------------


@transaction.atomic
def create_comment(
    *,
    actor,
    body,
    article=None,
    project=None,
    parent=None,
):
    """
    Create a top-level comment or one-level reply.

    Replies must share their parent's content target.
    """
    author = _get_actor_profile(actor)
    body = _require_text(body)

    _require_content_access(
        actor=actor,
        article=article,
        project=project,
    )

    if parent is not None:
        parent = (
            Comment.objects.select_for_update()
            .filter(
                pk=parent.pk,
            )
            .first()
        )

        if parent is None:
            raise ValidationError("The parent comment does not exist.")

        if parent.deleted_at is not None:
            raise ValidationError("You cannot reply to a deleted comment.")

        if parent.parent_id is not None:
            raise ValidationError("Replies cannot have further replies.")

        if parent.article_id != getattr(
            article, "pk", None
        ) or parent.project_id != getattr(project, "pk", None):
            raise ValidationError("A reply must target the same content as its parent.")

    comment = Comment.objects.create(
        author=author,
        body=body,
        parent=parent,
        **_resolve_target(article=article, project=project),
    )

    if parent is not None:
        recipient = parent.author.user
        event_type = Notification.EventType.REPLY
    elif article is not None:
        recipient = article.author.user
        event_type = Notification.EventType.COMMENT
    else:
        recipient = project.creator.user
        event_type = Notification.EventType.COMMENT

    create_notification(
        recipient=recipient,
        actor=actor,
        event_type=event_type,
        comment=comment,
    )

    return comment


@transaction.atomic
def edit_comment(*, actor, comment, body):
    _require_actor(actor)
    body = _require_text(body)

    comment = (
        Comment.objects.select_for_update()
        .filter(
            pk=comment.pk,
        )
        .first()
    )

    if comment is None:
        raise ValidationError("The comment does not exist.")

    if comment.deleted_at is not None:
        raise ValidationError("Deleted comments cannot be edited.")

    if comment.author.user_id != actor.pk:
        raise PermissionDenied("Only the comment author may edit it.")

    comment.body = body
    comment.edited_at = timezone.now()
    comment.save(update_fields=["body", "edited_at", "updated_at"])

    return comment


@transaction.atomic
def delete_comment(*, actor, comment):
    """
    Soft-delete a comment. Its replies and discussion history remain.
    """
    _require_actor(actor)

    comment = (
        Comment.objects.select_for_update()
        .filter(
            pk=comment.pk,
        )
        .first()
    )

    if comment is None:
        raise ValidationError("The comment does not exist.")

    if comment.deleted_at is not None:
        return comment

    if comment.author.user_id != actor.pk:
        raise PermissionDenied("Only the comment author may delete it.")

    comment.body = DELETED_COMMENT_TEXT
    comment.deleted_at = timezone.now()
    comment.deleted_by = actor
    comment.save(
        update_fields=[
            "body",
            "deleted_at",
            "deleted_by",
            "updated_at",
        ]
    )

    return comment


# ---------------------------------------------------------------------
# Reactions
# ---------------------------------------------------------------------


@transaction.atomic
def add_reaction(
    *,
    actor,
    article=None,
    project=None,
    reaction_type=Reaction.ReactionType.APPRECIATE,
):
    _require_content_access(
        actor=actor,
        article=article,
        project=project,
    )

    if reaction_type not in Reaction.ReactionType.values:
        raise ValidationError("Unsupported reaction type.")

    try:
        reaction, created = Reaction.objects.get_or_create(
            user=actor,
            reaction_type=reaction_type,
            **_resolve_target(article=article, project=project),
        )
    except IntegrityError:
        # Another request may have created the same reaction concurrently.
        reaction = Reaction.objects.get(
            user=actor,
            **_resolve_target(article=article, project=project),
        )
        created = False

    return reaction, created


@transaction.atomic
def remove_reaction(
    *,
    actor,
    article=None,
    project=None,
):
    _require_actor(actor)

    target = _resolve_target(article=article, project=project)

    deleted, _ = Reaction.objects.filter(
        user=actor,
        **target,
    ).delete()

    return deleted > 0


# ---------------------------------------------------------------------
# Follows
# ---------------------------------------------------------------------


@transaction.atomic
def follow_profile(*, actor, profile):
    _require_actor(actor)

    profile = (
        Profile.objects.select_for_update()
        .select_related(
            "user",
        )
        .filter(pk=profile.pk)
        .first()
    )

    if profile is None:
        raise ValidationError("The contributor profile does not exist.")

    if profile.user_id == actor.pk:
        raise ValidationError("You cannot follow your own profile.")

    if not profile.is_public:
        raise PermissionDenied("This contributor profile is private.")

    if not profile.user.is_active:
        raise ValidationError("This contributor account is inactive.")

    try:
        follow, created = Follow.objects.get_or_create(
            follower=actor,
            profile=profile,
        )
    except IntegrityError:
        follow = Follow.objects.get(
            follower=actor,
            profile=profile,
        )
        created = False

    if created:
        create_notification(
            recipient=profile.user,
            actor=actor,
            event_type=Notification.EventType.PROFILE_FOLLOW,
            profile=profile,
        )

    return follow, created


@transaction.atomic
def follow_organization(*, actor, organization):
    _require_actor(actor)

    try:
        follow, created = Follow.objects.get_or_create(
            follower=actor,
            organization=organization,
        )
    except IntegrityError:
        follow = Follow.objects.get(
            follower=actor,
            organization=organization,
        )
        created = False

    if created:
        from django.contrib.auth import get_user_model

        User = get_user_model()

        recipients = User.objects.filter(
            organization_memberships__organization=organization,
            organization_memberships__status=Membership.Status.ACTIVE,
            organization_memberships__role__in=[
                Membership.Role.OWNER,
                Membership.Role.ADMINISTRATOR,
            ],
            is_active=True,
        ).distinct()

        for recipient in recipients:
            create_notification(
                recipient=recipient,
                actor=actor,
                event_type=Notification.EventType.ORGANIZATION_FOLLOW,
                organization=organization,
            )

    return follow, created


@transaction.atomic
def unfollow(*, actor, follow):
    _require_actor(actor)

    follow = (
        Follow.objects.select_for_update()
        .filter(
            pk=follow.pk,
            follower=actor,
        )
        .first()
    )

    if follow is None:
        return False

    follow.delete()
    return True


# ---------------------------------------------------------------------
# Bookmarks
# ---------------------------------------------------------------------


@transaction.atomic
def add_bookmark(*, actor, article=None, project=None):
    _require_content_access(
        actor=actor,
        article=article,
        project=project,
    )

    try:
        bookmark, created = Bookmark.objects.get_or_create(
            user=actor,
            **_resolve_target(article=article, project=project),
        )
    except IntegrityError:
        bookmark = Bookmark.objects.get(
            user=actor,
            **_resolve_target(article=article, project=project),
        )
        created = False

    return bookmark, created


@transaction.atomic
def remove_bookmark(
    *,
    actor,
    article=None,
    project=None,
):
    _require_actor(actor)

    target = _resolve_target(article=article, project=project)

    deleted, _ = Bookmark.objects.filter(
        user=actor,
        **target,
    ).delete()

    return deleted > 0


# ---------------------------------------------------------------------
# Publication notification integration hooks
# ---------------------------------------------------------------------


def _publication_recipients(*, creator_profile, organization=None):
    """
    Return active followers of the creator and, where applicable,
    active followers of the publishing organization.
    """
    recipient_ids = set(
        Follow.objects.filter(
            profile=creator_profile,
        ).values_list("follower_id", flat=True)
    )

    if organization is not None:
        recipient_ids.update(
            Follow.objects.filter(
                organization=organization,
            ).values_list("follower_id", flat=True)
        )

    from django.contrib.auth import get_user_model

    User = get_user_model()

    return User.objects.filter(
        pk__in=recipient_ids,
        is_active=True,
    )


@transaction.atomic
def notify_article_published(*, article, actor):
    """
    Explicit hook for Publishing after an article is published.
    Call only after the publication state has been committed.
    """
    _require_actor(actor)

    if article.status != Article.Status.PUBLISHED:
        raise ValidationError("The article has not been published.")

    recipients = _publication_recipients(
        creator_profile=article.author,
        organization=article.organization,
    ).exclude(pk=actor.pk)

    notifications = []

    for recipient in recipients:
        notifications.append(
            create_notification(
                recipient=recipient,
                actor=actor,
                event_type=Notification.EventType.ARTICLE_PUBLISHED,
                article=article,
            )
        )

    return notifications


@transaction.atomic
def notify_project_published(*, project, actor):
    """
    Explicit hook for Portfolio after a project is published.
    """
    _require_actor(actor)

    if project.visibility != Project.Visibility.PUBLIC:
        raise ValidationError("The project is not public.")

    recipients = _publication_recipients(
        creator_profile=project.creator,
        organization=project.organization,
    ).exclude(pk=actor.pk)

    notifications = []

    for recipient in recipients:
        notifications.append(
            create_notification(
                recipient=recipient,
                actor=actor,
                event_type=Notification.EventType.PROJECT_PUBLISHED,
                project=project,
            )
        )

    return notifications
