from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from organizations.models import Organization
from profiles.models import Profile
from portfolio.models import Project
from publishing.models import Article


class ContentTarget(models.Model):
    """
    Abstract relationship shared by interactions targeting Articles
    or Projects. Exactly one target must be supplied.
    """

    article = models.ForeignKey(
        Article,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )
    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )

    class Meta:
        abstract = True


class Comment(ContentTarget):
    """
    A discussion contribution attached to an Article or Project.
    Replies are limited to one level.
    """

    author = models.ForeignKey(
        Profile,
        on_delete=models.PROTECT,
        related_name="community_comments",
    )
    parent = models.ForeignKey(
        "self",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="replies",
    )
    body = models.TextField()

    edited_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="deleted_community_comments",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(article__isnull=False, project__isnull=True)
                    | Q(article__isnull=True, project__isnull=False)
                ),
                name="com_comment_target_xor",
            ),
            models.CheckConstraint(
                condition=(
                    Q(deleted_at__isnull=True, deleted_by__isnull=True)
                    | Q(deleted_at__isnull=False, deleted_by__isnull=False)
                ),
                name="com_comment_deletion_pair",
            ),
        ]
        indexes = [
            models.Index(
                fields=["article", "-created_at"],
                name="com_comment_article_idx",
            ),
            models.Index(
                fields=["project", "-created_at"],
                name="com_comment_project_idx",
            ),
            models.Index(
                fields=["parent", "created_at"],
                name="com_comment_parent_idx",
            ),
            models.Index(
                fields=["author", "-created_at"],
                name="com_comment_author_idx",
            ),
        ]

    def clean(self):
        super().clean()

        if self.parent_id:
            parent = self.parent

            if parent.parent_id:
                raise ValidationError(
                    {"parent": "Replies cannot have further replies."}
                )

            if (
                parent.article_id != self.article_id
                or parent.project_id != self.project_id
            ):
                raise ValidationError(
                    {"parent": "A reply must target the same content as its parent."}
                )

    def __str__(self):
        return f"Comment by {self.author} on {self.created_at}"


class Reaction(ContentTarget):
    """
    A lightweight appreciation of an Article or Project.
    """

    class ReactionType(models.TextChoices):
        APPRECIATE = "appreciate", "Appreciate"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="community_reactions",
    )
    reaction_type = models.CharField(
        max_length=24,
        choices=ReactionType.choices,
        default=ReactionType.APPRECIATE,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(article__isnull=False, project__isnull=True)
                    | Q(article__isnull=True, project__isnull=False)
                ),
                name="com_reaction_target_xor",
            ),
            models.CheckConstraint(
                condition=Q(reaction_type__in=["appreciate"]),
                name="com_reaction_valid_type",
            ),
            models.UniqueConstraint(
                fields=["user", "article"],
                name="com_react_user_article",
            ),
            models.UniqueConstraint(
                fields=["user", "project"],
                name="com_react_user_project",
            ),
        ]
        indexes = [
            models.Index(
                fields=["article", "reaction_type"],
                name="com_react_article_idx",
            ),
            models.Index(
                fields=["project", "reaction_type"],
                name="com_react_project_idx",
            ),
        ]

    def __str__(self):
        return f"{self.user} appreciates content"


class Follow(models.Model):
    """
    A user follows either a contributor or an organization.
    """

    follower = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="community_follows",
    )
    profile = models.ForeignKey(
        Profile,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="followers",
    )
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="followers",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(profile__isnull=False, organization__isnull=True)
                    | Q(profile__isnull=True, organization__isnull=False)
                ),
                name="com_follow_target_xor",
            ),
            models.UniqueConstraint(
                fields=["follower", "profile"],
                name="com_follow_user_profile",
            ),
            models.UniqueConstraint(
                fields=["follower", "organization"],
                name="com_follow_user_org",
            ),
        ]
        indexes = [
            models.Index(
                fields=["follower", "-created_at"],
                name="com_follow_follower_idx",
            ),
            models.Index(
                fields=["profile", "-created_at"],
                name="com_follow_profile_idx",
            ),
            models.Index(
                fields=["organization", "-created_at"],
                name="com_follow_org_idx",
            ),
        ]

    def __str__(self):
        target = self.profile or self.organization
        return f"{self.follower} follows {target}"


class Bookmark(ContentTarget):
    """
    A private saved reference to an Article or Project.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="community_bookmarks",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(article__isnull=False, project__isnull=True)
                    | Q(article__isnull=True, project__isnull=False)
                ),
                name="com_bookmark_target_xor",
            ),
            models.UniqueConstraint(
                fields=["user", "article"],
                name="com_bookmark_user_article",
            ),
            models.UniqueConstraint(
                fields=["user", "project"],
                name="com_bookmark_user_project",
            ),
        ]
        indexes = [
            models.Index(
                fields=["user", "-created_at"],
                name="com_bookmark_user_idx",
            ),
        ]

    def __str__(self):
        target = self.article or self.project
        return f"{self.user} bookmarked {target}"


class Notification(models.Model):
    """
    An in-app notification for a user.
    Each notification references exactly one explicit target.
    """

    class EventType(models.TextChoices):
        COMMENT = "comment", "New comment"
        REPLY = "reply", "Comment reply"
        PROFILE_FOLLOW = "profile_follow", "New follower"
        ORGANIZATION_FOLLOW = "organization_follow", "Organization followed"
        ARTICLE_PUBLISHED = "article_published", "Article published"
        PROJECT_PUBLISHED = "project_published", "Project published"

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="community_notifications",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="community_notifications_sent",
    )

    event_type = models.CharField(
        max_length=32,
        choices=EventType.choices,
    )

    article = models.ForeignKey(
        Article,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="community_notifications",
    )
    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="community_notifications",
    )
    comment = models.ForeignKey(
        Comment,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="notifications",
    )
    profile = models.ForeignKey(
        Profile,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="community_notifications",
    )
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="community_notifications",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(
                        article__isnull=False,
                        project__isnull=True,
                        comment__isnull=True,
                        profile__isnull=True,
                        organization__isnull=True,
                    )
                    | Q(
                        article__isnull=True,
                        project__isnull=False,
                        comment__isnull=True,
                        profile__isnull=True,
                        organization__isnull=True,
                    )
                    | Q(
                        article__isnull=True,
                        project__isnull=True,
                        comment__isnull=False,
                        profile__isnull=True,
                        organization__isnull=True,
                    )
                    | Q(
                        article__isnull=True,
                        project__isnull=True,
                        comment__isnull=True,
                        profile__isnull=False,
                        organization__isnull=True,
                    )
                    | Q(
                        article__isnull=True,
                        project__isnull=True,
                        comment__isnull=True,
                        profile__isnull=True,
                        organization__isnull=False,
                    )
                ),
                name="com_notification_target_xor",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        event_type__in=["comment", "reply"],
                        comment__isnull=False,
                        article__isnull=True,
                        project__isnull=True,
                        profile__isnull=True,
                        organization__isnull=True,
                    )
                    | Q(
                        event_type="profile_follow",
                        profile__isnull=False,
                        article__isnull=True,
                        project__isnull=True,
                        comment__isnull=True,
                        organization__isnull=True,
                    )
                    | Q(
                        event_type="organization_follow",
                        organization__isnull=False,
                        article__isnull=True,
                        project__isnull=True,
                        comment__isnull=True,
                        profile__isnull=True,
                    )
                    | Q(
                        event_type="article_published",
                        article__isnull=False,
                        project__isnull=True,
                        comment__isnull=True,
                        profile__isnull=True,
                        organization__isnull=True,
                    )
                    | Q(
                        event_type="project_published",
                        project__isnull=False,
                        article__isnull=True,
                        comment__isnull=True,
                        profile__isnull=True,
                        organization__isnull=True,
                    )
                ),
                name="com_notification_event_target",
            ),
            models.CheckConstraint(
                condition=Q(
                    event_type__in=[
                        "comment",
                        "reply",
                        "profile_follow",
                        "organization_follow",
                        "article_published",
                        "project_published",
                    ]
                ),
                name="com_notification_valid_event",
            ),
        ]
        indexes = [
            models.Index(
                fields=["recipient", "read_at", "-created_at"],
                name="com_notif_recipient_idx",
            ),
            models.Index(
                fields=["recipient", "-created_at"],
                name="com_notif_recent_idx",
            ),
        ]

    def __str__(self):
        return f"{self.get_event_type_display()} for {self.recipient}"
