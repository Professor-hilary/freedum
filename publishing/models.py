from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from organizations.models import Organization
from profiles.models import Profile
from taxonomy.models import Category, EditorialDivision, Tag


class Article(models.Model):

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        IN_REVIEW = "in_review", "In Review"
        REVISION_REQUESTED = "revision_requested", "Revision Requested"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        PUBLISHED = "published", "Published"
        ARCHIVED = "archived", "Archived"

    # Ownership and publication identity
    author = models.ForeignKey(
        Profile,
        on_delete=models.PROTECT,
        related_name="articles",
    )

    organization = models.ForeignKey(
        Organization,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="articles",
    )

    # Editorial classification
    division = models.ForeignKey(
        EditorialDivision,
        on_delete=models.PROTECT,
        related_name="articles",
    )

    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="articles",
    )

    tags = models.ManyToManyField(
        Tag,
        blank=True,
        related_name="articles",
    )

    # Article content
    title = models.CharField(max_length=240)
    slug = models.SlugField(max_length=180, unique=True)
    summary = models.TextField(blank=True)
    body = models.TextField(blank=True)

    # Editorial lifecycle
    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.DRAFT,
    )

    current_review_round = models.PositiveIntegerField(default=0)

    published_at = models.DateTimeField(null=True, blank=True)

    published_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="published_articles",
    )

    # Record keeping
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["status", "-created_at"],
                name="pub_article_status_created_idx",
            ),
            models.Index(
                fields=["division", "status"],
                name="pub_article_div_status_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    status__in=[
                        "draft",
                        "in_review",
                        "revision_requested",
                        "approved",
                        "rejected",
                        "published",
                        "archived",
                    ]
                ),
                name="pub_article_valid_status",
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(status="published")
                    | (Q(published_at__isnull=False) & Q(published_by__isnull=False))
                ),
                name="pub_published_requires_metadata",
            ),
        ]

    def clean(self):
        super().clean()

        if (
            self.category_id
            and self.division_id
            and self.category.division_id != self.division_id
        ):
            raise ValidationError(
                {
                    "category": (
                        "The selected category must belong "
                        "to the selected editorial division."
                    )
                }
            )

    def __str__(self):
        return self.title


class ArticleReview(models.Model):

    class Decision(models.TextChoices):
        APPROVED = "approved", "Approved"
        REVISION_REQUESTED = (
            "revision_requested",
            "Revision Requested",
        )
        REJECTED = "rejected", "Rejected"

    article = models.ForeignKey(
        Article,
        on_delete=models.CASCADE,
        related_name="reviews",
    )

    review_round = models.PositiveIntegerField(default=1)

    reviewer = models.ForeignKey(
        Profile,
        on_delete=models.PROTECT,
        related_name="article_reviews",
    )

    decision = models.CharField(
        max_length=24,
        choices=Decision.choices,
    )

    feedback = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

        indexes = [
            models.Index(
                fields=["article", "-created_at"],
                name="pub_review_article_created_idx",
            ),
            models.Index(
                fields=["reviewer", "-created_at"],
                name="pub_rev_reviewer_created_idx",
            ),
        ]

        constraints = [
            models.CheckConstraint(
                condition=Q(
                    decision__in=[
                        "approved",
                        "revision_requested",
                        "rejected",
                    ]
                ),
                name="pub_review_valid_decision",
            ),
            # models.UniqueConstraint(
            #     fields=["article", "review_round", "reviewer"],
            #     name="pub_unique_review_round",
            # ),
            models.UniqueConstraint(
                fields=["article", "review_round"],
                name="pub_unique_review_decision",
            ),
            models.CheckConstraint(
                condition=Q(review_round__gte=1),
                name="pub_review_round_positive",
            ),
        ]

    def __str__(self):
        return f"{self.article.title} u2014 " f"{self.get_decision_display()}"


class ArticleWorkflowEvent(models.Model):
    class EventType(models.TextChoices):
        RETURNED_FOR_REVISION = (
            "returned_for_revision",
            "Returned for Revision",
        )

    article = models.ForeignKey(
        Article,
        on_delete=models.CASCADE,
        related_name="workflow_events",
    )

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="article_workflow_events",
    )

    event_type = models.CharField(
        max_length=32,
        choices=EventType.choices,
    )

    from_status = models.CharField(max_length=24)
    to_status = models.CharField(max_length=24)

    review_round = models.PositiveIntegerField()

    note = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]

        indexes = [
            models.Index(
                fields=["article", "created_at"],
                name="pub_workflow_article_idx",
            ),
        ]

    def __str__(self):
        return (
            f"{self.article.title} — "
            f"{self.get_event_type_display()}"
        )


class ArticleReviewAssignment(models.Model):
    article = models.ForeignKey(
        Article,
        on_delete=models.CASCADE,
        related_name="review_assignments",
    )

    review_round = models.PositiveIntegerField()

    reviewer = models.ForeignKey(
        Profile,
        on_delete=models.PROTECT,
        related_name="assigned_article_reviews",
    )

    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="article_review_assignments",
    )

    assigned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["article", "review_round"]

        constraints = [
            models.UniqueConstraint(
                fields=["article", "review_round"],
                name="pub_unique_review_assignment",
            ),
            models.CheckConstraint(
                condition=Q(review_round__gte=1),
                name="pub_assignment_round_positive",
            ),
        ]

        indexes = [
            models.Index(
                fields=["reviewer", "-assigned_at"],
                name="pub_assign_reviewer_idx",
            ),
        ]

    def __str__(self):
        return (
            f"{self.article.title} u2014 "
            f"Round {self.review_round} u2014 "
            f"{self.reviewer.display_name}"
        )


class ArticleRevision(models.Model):
    article = models.ForeignKey(
        Article,
        on_delete=models.CASCADE,
        related_name="revisions",
    )

    revision_number = models.PositiveIntegerField()

    # Content snapshot
    title = models.CharField(max_length=240)
    slug = models.SlugField(max_length=180)
    summary = models.TextField(blank=True)
    body = models.TextField(blank=True)

    # Editorial classification snapshot
    division = models.ForeignKey(
        EditorialDivision,
        on_delete=models.PROTECT,
        related_name="article_revisions",
    )

    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="article_revisions",
    )

    organization = models.ForeignKey(
        Organization,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="article_revisions",
    )

    tags = models.ManyToManyField(
        Tag,
        blank=True,
        related_name="article_revisions",
    )

    # Revision authorship
    created_by = models.ForeignKey(
        Profile,
        on_delete=models.PROTECT,
        related_name="article_revisions",
    )

    change_summary = models.CharField(max_length=300, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["article", "revision_number"]

        constraints = [
            models.UniqueConstraint(
                fields=["article", "revision_number"],
                name="pub_unique_article_revision",
            ),
            models.CheckConstraint(
                condition=Q(revision_number__gte=1),
                name="pub_revision_number_positive",
            ),
        ]

        indexes = [
            models.Index(
                fields=["article", "-created_at"],
                name="pub_rev_article_created_idx",
            ),
        ]

    def __str__(self):
        return f"{self.article.title} " f"u2014 Revision {self.revision_number}"


class EditorialAssignment(models.Model):

    class Role(models.TextChoices):
        DIVISION_EDITOR = "division_editor", "Division Editor"
        REVIEWER = "reviewer", "Reviewer"

    profile = models.ForeignKey(
        Profile,
        on_delete=models.PROTECT,
        related_name="editorial_assignments",
    )

    division = models.ForeignKey(
        EditorialDivision,
        on_delete=models.PROTECT,
        related_name="editorial_assignments",
    )

    role = models.CharField(
        max_length=24,
        choices=Role.choices,
    )

    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="granted_editorial_assignments",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    revoked_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="revoked_editorial_assignments",
    )

    class Meta:
        ordering = ["division", "profile", "-created_at"]

        constraints = [
            models.CheckConstraint(
                condition=Q(role__in=["division_editor", "reviewer"]),
                name="pub_assignment_valid_role",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        revoked_at__isnull=True,
                        revoked_by__isnull=True,
                    )
                    | Q(
                        revoked_at__isnull=False,
                        revoked_by__isnull=False,
                    )
                ),
                name="pub_assignment_revocation_actor",
            ),
            models.UniqueConstraint(
                fields=["profile", "division", "role"],
                condition=Q(revoked_at__isnull=True),
                name="pub_unique_active_assignment",
            ),
        ]

        indexes = [
            models.Index(
                fields=["division", "role", "revoked_at"],
                name="pub_assign_div_role_idx",
            ),
        ]

    @property
    def is_active(self):
        return self.revoked_at is None

    def __str__(self):
        return (
            f"{self.profile.display_name} u2014 "
            f"{self.division.name} u2014 "
            f"{self.get_role_display()}"
        )
