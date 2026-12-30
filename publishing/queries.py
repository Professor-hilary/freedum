from django.utils import timezone
from organizations.models import Membership

from taxonomy.models import Category, EditorialDivision, Tag
from django.db.models import F, Prefetch, Q

from profiles.models import Profile
from .models import (
    Article,
    ArticleReviewAssignment,
    EditorialAssignment,
)


def public_articles():
    """
    Return articles that are currently published.

    Publication status, not publication metadata alone,
    determines public visibility.
    """
    return (
        Article.objects.filter(
            status=Article.Status.PUBLISHED,
            published_at__lte=timezone.now(),
        )
        .select_related(
            "author",
            "author__user",
            "organization",
            "division",
            "category",
            "published_by",
        )
        .prefetch_related(
            Prefetch(
                "tags",
                queryset=Tag.objects.filter(is_active=True),
            )
        )
        .order_by("-published_at", "-created_at")
    )


def public_divisions():
    return EditorialDivision.objects.filter(
        is_active=True,
    ).order_by("display_order", "name")


def public_categories(*, division):
    return Category.objects.filter(
        division=division,
        is_active=True,
    ).order_by("display_order", "name")


def contributor_articles(*, actor):
    """
    Return articles the authenticated actor is authorized to manage.

    Individual authors can manage their own individual articles.

    Organization members can manage their own attributed articles
    while their membership is active. Organization owners,
    administrators, and editors can manage all articles belonging
    to their organization.
    """
    if not actor or not actor.is_authenticated:
        return Article.objects.none()

    organization_editor_roles = [
        Membership.Role.OWNER,
        Membership.Role.ADMINISTRATOR,
        Membership.Role.EDITOR,
    ]

    individual_articles = Q(
        organization__isnull=True,
        author__user=actor,
    )

    organization_articles = Q(
        organization__memberships__user=actor,
        organization__memberships__status=Membership.Status.ACTIVE,
    ) & (
        Q(author__user=actor)
        | Q(
            organization__memberships__role__in=organization_editor_roles,
        )
    )

    return (
        Article.objects.filter(
            individual_articles | organization_articles,
        )
        .select_related(
            "author",
            "author__user",
            "organization",
            "division",
            "category",
        )
        .prefetch_related("tags")
        .distinct()
        .order_by("-updated_at", "-created_at")
    )


EDITORIAL_QUEUE_STATUSES = (
    Article.Status.IN_REVIEW,
    Article.Status.REVISION_REQUESTED,
    Article.Status.APPROVED,
    Article.Status.REJECTED,
    Article.Status.PUBLISHED,
)

REVIEWER_QUEUE_STATUSES = (
    Article.Status.IN_REVIEW,
    Article.Status.REVISION_REQUESTED,
    Article.Status.APPROVED,
    Article.Status.PUBLISHED,
)


def editorial_articles(*, actor):
    if not actor or not actor.is_authenticated:
        return Article.objects.none()

    profile = Profile.objects.filter(user=actor).first()

    if profile is None:
        return Article.objects.none()

    editor_divisions = EditorialAssignment.objects.filter(
        profile=profile,
        role=EditorialAssignment.Role.DIVISION_EDITOR,
        revoked_at__isnull=True,
        division__is_active=True,
    ).values_list("division_id", flat=True)

    assigned_articles = ArticleReviewAssignment.objects.filter(
        reviewer=profile,
        article__status__in=REVIEWER_QUEUE_STATUSES,
        review_round=F("article__current_review_round"),
    ).values_list("article_id", flat=True)

    return (
        Article.objects.filter(
            Q(
                division_id__in=editor_divisions,
                status__in=EDITORIAL_QUEUE_STATUSES,
            )
            | Q(pk__in=assigned_articles)
        )
        .select_related(
            "author",
            "author__user",
            "division",
            "category",
            "organization",
        )
        .distinct()
        .order_by("-updated_at", "-created_at")
    )
