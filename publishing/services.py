from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.db.models import Max

from governance.models import GovernanceAssignment
from governance.services import has_active_governance_role
from organizations.models import Membership
from profiles.models import Profile
from taxonomy.models import EditorialDivision, Tag

from .models import (
    Article,
    ArticleRevision,
    ArticleReview,
    ArticleReviewAssignment,
    ArticleWorkflowEvent,
    EditorialAssignment,
)


ORGANIZATION_EDITOR_ROLES = {
    Membership.Role.OWNER,
    Membership.Role.ADMINISTRATOR,
    Membership.Role.EDITOR,
}


def _require_division_editor(actor, division):
    is_division_editor = EditorialAssignment.objects.filter(
        profile__user=actor,
        division=division,
        role=EditorialAssignment.Role.DIVISION_EDITOR,
        revoked_at__isnull=True,
    ).exists()

    if not is_division_editor:
        raise ValidationError(
            "Only an active Division Editor appointed to this division "
            "may perform this editorial action."
        )


def _require_authenticated_actor(actor):
    if not actor or not actor.is_authenticated or not actor.is_active:
        raise ValidationError("An active authenticated user is required.")


def _require_editorial_manager(actor, division, target_role):
    """
    Governance Administrators manage Division Editor appointments.

    Division Editors manage Reviewer appointments within
    their own division.
    """
    if target_role == EditorialAssignment.Role.DIVISION_EDITOR:
        if not has_active_governance_role(
            actor,
            GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR,
        ):
            raise ValidationError(
                "Only Governance Administrators may appoint or revoke "
                "Division Editors."
            )
        return

    if target_role == EditorialAssignment.Role.REVIEWER:
        _require_division_editor(actor, division)
        return

    raise ValidationError("Unsupported editorial assignment role.")


@transaction.atomic
def assign_editorial_assignment(
    *,
    actor,
    profile,
    division,
    role,
):
    """
    Appoint a contributor to an editorial role.

    Freedum administrators may appoint division editors and
    reviewers across all divisions.

    Active division editors may appoint reviewers only within
    their own division.

    Previous revoked appointments are retained as history.
    """
    _require_authenticated_actor(actor)

    if role not in EditorialAssignment.Role.values:
        raise ValidationError("Invalid editorial assignment role.")

    if not isinstance(profile, Profile):
        raise ValidationError("A valid contributor profile is required.")

    if not isinstance(division, EditorialDivision):
        raise ValidationError("A valid editorial division is required.")

    # Lock the division to serialize appointment changes
    # within that division.
    division = EditorialDivision.objects.select_for_update().get(pk=division.pk)

    if not division.is_active:
        raise ValidationError(
            "Editorial assignments cannot be made in an inactive division."
        )

    profile = Profile.objects.select_related("user").get(pk=profile.pk)

    if not profile.user.is_active:
        raise ValidationError(
            "Editorial authority cannot be assigned to an inactive account."
        )

    if profile.user_id == actor.pk:
        raise ValidationError("You cannot grant editorial authority to yourself.")

    _require_editorial_manager(actor, division, role)

    already_assigned = EditorialAssignment.objects.filter(
        profile=profile,
        division=division,
        role=role,
        revoked_at__isnull=True,
    ).exists()

    if already_assigned:
        raise ValidationError(
            "This contributor already holds this active editorial assignment."
        )

    try:
        with transaction.atomic():
            assignment = EditorialAssignment.objects.create(
                profile=profile,
                division=division,
                role=role,
                assigned_by=actor,
            )
    except IntegrityError:
        raise ValidationError("This editorial assignment already exists.")

    return assignment


@transaction.atomic
def revoke_editorial_assignment(*, actor, assignment):
    """
    Revoke an active editorial assignment without deleting history.

    Administrators may revoke any assignment.

    Active division editors may revoke reviewer assignments
    only within their own division.
    """
    _require_authenticated_actor(actor)

    if not isinstance(assignment, EditorialAssignment):
        raise ValidationError("A valid editorial assignment is required.")

    # Obtain the division ID before locking the division.
    assignment_reference = EditorialAssignment.objects.only("division_id").get(
        pk=assignment.pk
    )

    division = EditorialDivision.objects.select_for_update().get(
        pk=assignment_reference.division_id
    )

    assignment = EditorialAssignment.objects.select_for_update(of=("self",)).get(
        pk=assignment.pk
    )

    if assignment.revoked_at is not None:
        raise ValidationError("This editorial assignment has already been revoked.")

    _require_editorial_manager(
        actor,
        division,
        assignment.role,
    )

    assignment.revoked_at = timezone.now()
    assignment.revoked_by = actor

    assignment.save(
        update_fields=[
            "revoked_at",
            "revoked_by",
        ]
    )

    return assignment


@transaction.atomic
def assign_article_reviewer(*, article, reviewer, actor):
    """
    Assign an authorized division reviewer to an article's current
    review round.

    Only superusers and active division editors may make assignments.
    A reviewer must hold an active reviewer appointment in the
    article's division.

    Each article may have only one designated reviewer per round.
    Existing assignments are never silently replaced.
    """
    _require_authenticated_actor(actor)

    if not isinstance(article, Article):
        raise ValidationError("A valid article is required.")

    if not isinstance(reviewer, Profile):
        raise ValidationError("A valid reviewer profile is required.")

    try:
        locked_article = (
            Article.objects.select_for_update(of=("self",))
            .select_related("author")
            .get(pk=article.pk)
        )
    except Article.DoesNotExist:
        raise ValidationError("The article does not exist.")

    if locked_article.status != Article.Status.IN_REVIEW:
        raise ValidationError(
            "A reviewer can only be assigned to an article under review."
        )

    if locked_article.current_review_round < 1:
        raise ValidationError("The article does not have a valid review round.")

    # Lock the division so reviewer appointment and revocation
    # operations cannot race with this assignment.
    division = EditorialDivision.objects.select_for_update().get(
        pk=locked_article.division_id
    )

    if not division.is_active:
        raise ValidationError("Reviewers cannot be assigned in an inactive division.")

    # Reuse the existing editorial authority policy.
    _require_division_editor(actor, division)

    try:
        reviewer = Profile.objects.select_related("user").get(pk=reviewer.pk)
    except Profile.DoesNotExist:
        raise ValidationError("The reviewer profile does not exist.")

    if not reviewer.user.is_active:
        raise ValidationError("An inactive account cannot review articles.")

    if reviewer.pk == locked_article.author_id:
        raise ValidationError("An article's author cannot review their own article.")

    has_active_appointment = EditorialAssignment.objects.filter(
        profile=reviewer,
        division=division,
        role=EditorialAssignment.Role.REVIEWER,
        revoked_at__isnull=True,
    ).exists()

    if not has_active_appointment:
        raise ValidationError(
            "The selected contributor is not an active reviewer "
            "in this editorial division."
        )

    review_round = locked_article.current_review_round

    already_assigned = ArticleReviewAssignment.objects.filter(
        article=locked_article,
        review_round=review_round,
    ).exists()

    if already_assigned:
        raise ValidationError(
            "A reviewer has already been assigned for this review round."
        )

    try:
        with transaction.atomic():
            assignment = ArticleReviewAssignment.objects.create(
                article=locked_article,
                review_round=review_round,
                reviewer=reviewer,
                assigned_by=actor,
            )
    except IntegrityError:
        raise ValidationError(
            "A reviewer has already been assigned for this review round."
        )

    return assignment


def _get_actor_profile(actor):
    try:
        return Profile.objects.get(user=actor)
    except Profile.DoesNotExist:
        raise ValidationError("The acting user must have a contributor profile.")


@transaction.atomic
def submit_article_review(*, article, decision, feedback="", actor):
    """
    Record the assigned reviewer's decision for the article's
    current review round.

    The review record and article status transition are atomic.
    Approval does not publish the article.
    """
    _require_authenticated_actor(actor)

    if not isinstance(article, Article):
        raise ValidationError("A valid article is required.")

    valid_decisions = {choice for choice, _label in ArticleReview.Decision.choices}

    if decision not in valid_decisions:
        raise ValidationError("A valid review decision is required.")

    feedback = feedback.strip()

    if (
        decision
        in {
            ArticleReview.Decision.REVISION_REQUESTED,
            ArticleReview.Decision.REJECTED,
        }
        and not feedback
    ):
        raise ValidationError(
            "Feedback is required when requesting revisions or rejecting an article."
        )

    reviewer = _get_actor_profile(actor)

    try:
        locked_article = (
            Article.objects.select_for_update(of=("self",))
            .select_related("author")
            .get(pk=article.pk)
        )
    except Article.DoesNotExist:
        raise ValidationError("The article does not exist.")

    if locked_article.status != Article.Status.IN_REVIEW:
        raise ValidationError(
            "A review decision can only be submitted while an article is under review."
        )

    review_round = locked_article.current_review_round

    if review_round < 1:
        raise ValidationError("The article does not have a valid review round.")

    if reviewer.pk == locked_article.author_id:
        raise ValidationError("An article's author cannot review their own article.")

    has_assignment = ArticleReviewAssignment.objects.filter(
        article=locked_article,
        review_round=review_round,
        reviewer=reviewer,
    ).exists()

    if not has_assignment:
        raise ValidationError(
            "You are not the assigned reviewer for this article's current review round."
        )

    status_by_decision = {
        ArticleReview.Decision.APPROVED: Article.Status.APPROVED,
        ArticleReview.Decision.REVISION_REQUESTED: (Article.Status.REVISION_REQUESTED),
        ArticleReview.Decision.REJECTED: Article.Status.REJECTED,
    }

    try:
        with transaction.atomic():
            review = ArticleReview.objects.create(
                article=locked_article,
                review_round=review_round,
                reviewer=reviewer,
                decision=decision,
                feedback=feedback,
            )

            locked_article.status = status_by_decision[decision]
            locked_article.save(update_fields=["status", "updated_at"])

    except IntegrityError:
        raise ValidationError(
            "A review decision has already been recorded for this review round."
        )

    return review


@transaction.atomic
def return_rejected_article_for_revision(*, article, actor, note):
    """
    Return a rejected article to its author for revision.

    The original rejection, reviewer assignment and feedback remain
    immutable historical records.
    """

    _require_authenticated_actor(actor)

    if not isinstance(article, Article):
        raise ValidationError("A valid article is required.")

    note = (note or "").strip()

    if len(note) < 5:
        raise ValidationError(
            "A meaningful explanation is required when returning an article."
        )

    try:
        locked_article = (
            Article.objects.select_for_update(of=("self",))
            .select_related("author", "division")
            .get(pk=article.pk)
        )
    except Article.DoesNotExist:
        raise ValidationError("The article does not exist.")

    if locked_article.status != Article.Status.REJECTED:
        raise ValidationError("Only rejected articles can be returned for revision.")

    division = EditorialDivision.objects.select_for_update().get(
        pk=locked_article.division_id,
    )

    if not division.is_active:
        raise ValidationError(
            "Articles in inactive divisions cannot be returned for revision."
        )

    _require_division_editor(actor, division)

    event = ArticleWorkflowEvent.objects.create(
        article=locked_article,
        actor=actor,
        event_type=ArticleWorkflowEvent.EventType.RETURNED_FOR_REVISION,
        from_status=Article.Status.REJECTED,
        to_status=Article.Status.REVISION_REQUESTED,
        review_round=locked_article.current_review_round,
        note=note,
    )

    locked_article.status = Article.Status.REVISION_REQUESTED
    locked_article.save(update_fields=["status", "updated_at"])

    return locked_article, event


@transaction.atomic
def publish_article(*, article, actor):
    """
    Publish an approved article.

    Publication is restricted to active Division Editors
    appointed to the article's editorial division.

    Review approval and publication are separate actions.
    """

    _require_authenticated_actor(actor)

    if not isinstance(article, Article):
        raise ValidationError("A valid article is required.")

    try:
        locked_article = Article.objects.select_for_update(of=("self",)).get(
            pk=article.pk
        )
    except Article.DoesNotExist:
        raise ValidationError("The article does not exist.")

    if locked_article.status != Article.Status.APPROVED:
        raise ValidationError("Only approved articles can be published.")

    # Authors must never make the final publication decision
    # on their own work, regardless of their editorial privileges.
    if locked_article.author.user_id == actor.pk:
        raise ValidationError("Authors cannot publish their own articles.")

    # Anyone who has reviewed this article in any review round
    # is excluded from making its final publication decision.
    has_reviewed_article = ArticleReview.objects.filter(
        article=locked_article,
        reviewer__user_id=actor.pk,
    ).exists()

    if has_reviewed_article:
        raise ValidationError(
            "A reviewer cannot publish an article they have reviewed."
        )

    # Lock the division to serialize publication against
    # editorial appointment and revocation operations.
    try:
        division = EditorialDivision.objects.select_for_update().get(
            pk=locked_article.division_id
        )
    except EditorialDivision.DoesNotExist:
        raise ValidationError("The article's editorial division does not exist.")

    if not division.is_active:
        raise ValidationError(
            "Articles in inactive editorial divisions cannot be published."
        )

    _require_division_editor(actor, division)

    locked_article.status = Article.Status.PUBLISHED
    locked_article.published_at = timezone.now()
    locked_article.published_by = actor

    locked_article.save(
        update_fields=[
            "status",
            "published_at",
            "published_by",
            "updated_at",
        ]
    )

    return locked_article


def _get_active_tags(tags):
    tag_ids = {tag.pk for tag in tags}

    if not tag_ids:
        return []

    active_tags = list(
        Tag.objects.filter(
            pk__in=tag_ids,
            is_active=True,
        )
    )

    if len(active_tags) != len(tag_ids):
        raise ValidationError("One or more selected tags are invalid or inactive.")

    return active_tags


def _require_organization_editor(actor, organization):
    allowed = Membership.objects.filter(
        organization=organization,
        user=actor,
        status=Membership.Status.ACTIVE,
        role__in=ORGANIZATION_EDITOR_ROLES,
    ).exists()

    if not allowed:
        raise ValidationError(
            "You do not have permission to manage this " "organization's articles."
        )


def _require_active_organization_author(author, organization):
    allowed = Membership.objects.filter(
        organization=organization,
        user=author.user,
        status=Membership.Status.ACTIVE,
    ).exists()

    if not allowed:
        raise ValidationError(
            "The attributed author must be an active member "
            "of the publishing organization."
        )


def _require_article_editor(actor, article):
    if article.organization_id is None:
        if article.author.user_id == actor.pk:
            return

        raise ValidationError("You do not have permission to edit this article.")

    if article.author.user_id == actor.pk:
        active_membership = Membership.objects.filter(
            organization=article.organization,
            user=actor,
            status=Membership.Status.ACTIVE,
        ).exists()

        if active_membership:
            return

    _require_organization_editor(actor, article.organization)


def _create_revision(*, article, created_by, change_summary=""):
    latest_number = article.revisions.aggregate(latest=Max("revision_number"))["latest"]

    revision = ArticleRevision(
        article=article,
        revision_number=(latest_number or 0) + 1,
        title=article.title,
        slug=article.slug,
        summary=article.summary,
        body=article.body,
        division=article.division,
        category=article.category,
        organization=article.organization,
        created_by=created_by,
        change_summary=change_summary,
    )

    revision.full_clean()
    revision.save()

    revision.tags.set(article.tags.all())
    return revision


@transaction.atomic
def create_article(
    *,
    actor,
    author,
    division,
    category,
    title,
    slug,
    summary="",
    body="",
    organization=None,
    tags=(),
    change_summary="Initial article draft.",
):
    """
    Create a draft and its first immutable revision.

    The actor performs the operation. The author receives attribution.
    These may be different people for organizational articles.
    """
    _require_authenticated_actor(actor)

    if not isinstance(author, Profile):
        raise ValidationError("A valid contributor profile is required.")

    acting_profile = _get_actor_profile(actor)
    selected_tags = _get_active_tags(tags)

    if organization is None:
        if author.user_id != actor.pk:
            raise ValidationError(
                "You may only create an individual article "
                "under your own authorship."
            )
    else:
        _require_organization_editor(actor, organization)
        _require_active_organization_author(author, organization)

    article = Article(
        author=author,
        organization=organization,
        division=division,
        category=category,
        title=title,
        slug=slug,
        summary=summary,
        body=body,
        status=Article.Status.DRAFT,
    )

    article.full_clean()
    article.save()
    article.tags.set(selected_tags)

    revision = _create_revision(
        article=article,
        created_by=acting_profile,
        change_summary=change_summary,
    )

    return article, revision


@transaction.atomic
def save_article(
    *,
    article,
    actor,
    title,
    slug,
    division,
    category,
    summary="",
    body="",
    tags=None,
    change_summary="",
):
    """
    Save meaningful editorial changes and create a revision.

    Only drafts and articles awaiting requested revisions can be edited
    through this service. A revised article returns to Draft.
    """
    _require_authenticated_actor(actor)

    article = (
        Article.objects.select_for_update(of=("self",))
        .select_related("author", "organization")
        .get(pk=article.pk)
    )

    _require_article_editor(actor, article)

    if article.status not in {
        Article.Status.DRAFT,
        Article.Status.REVISION_REQUESTED,
    }:
        raise ValidationError(
            "Only draft articles or articles with requested revisions " "can be edited."
        )

    acting_profile = _get_actor_profile(actor)

    selected_tags = _get_active_tags(tags) if tags is not None else None

    old_tag_ids = set(article.tags.values_list("pk", flat=True))

    new_tag_ids = (
        {tag.pk for tag in selected_tags} if selected_tags is not None else old_tag_ids
    )

    changed = any(
        [
            article.title != title,
            article.slug != slug,
            article.summary != summary,
            article.body != body,
            article.division_id != division.pk,
            article.category_id != category.pk,
            old_tag_ids != new_tag_ids,
        ]
    )

    if not changed:
        return article, None

    article.title = title
    article.slug = slug
    article.summary = summary
    article.body = body
    article.division = division
    article.category = category

    # A substantive response to requested revisions returns to Draft.
    article.status = Article.Status.DRAFT

    article.full_clean()
    article.save()
    if selected_tags is not None:
        article.tags.set(selected_tags)

    revision = _create_revision(
        article=article,
        created_by=acting_profile,
        change_summary=change_summary,
    )

    return article, revision


@transaction.atomic
def submit_article_for_review(*, article, actor):
    """
    Submit an article for editorial review.

    Only draft and revision-requested articles may be submitted.
    Each successful submission starts a new review round.
    """

    _require_authenticated_actor(actor)

    try:
        locked_article = (
            Article.objects.select_for_update(of=("self",))
            .select_related("author", "organization")
            .get(pk=article.pk)
        )
    except Article.DoesNotExist:
        raise ValidationError("The article does not exist.")

    if locked_article.status not in {
        Article.Status.DRAFT,
        Article.Status.REVISION_REQUESTED,
    }:
        raise ValidationError(
            "Only draft or revision-requested articles can be submitted for review."
        )

    _require_article_editor(actor, locked_article)

    locked_article.status = Article.Status.IN_REVIEW
    locked_article.current_review_round += 1

    locked_article.save(
        update_fields=[
            "status",
            "current_review_round",
            "updated_at",
        ]
    )

    return locked_article
