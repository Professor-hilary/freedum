from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Count, Exists, OuterRef, Q
from django.db import IntegrityError, transaction
from django.utils.text import slugify
from uuid import uuid4

from governance.models import GovernanceAssignment
from governance.services import has_active_governance_role
from profiles.models import Profile
from taxonomy.models import Category, EditorialDivision

from .forms import (
    ArticleCreateForm,
    ArticleReviewForm,
    ArticleReturnForRevisionForm,
    EditorialAssignmentForm,
    ReviewerAssignmentForm,
)

from .models import (
    Article,
    ArticleReview,
    ArticleReviewAssignment,
    ArticleWorkflowEvent,
    EditorialAssignment,
)

from .services import (
    assign_article_reviewer,
    assign_editorial_assignment,
    create_article,
    publish_article,
    save_article,
    submit_article_for_review,
    submit_article_review,
    return_rejected_article_for_revision,
    revoke_editorial_assignment,
)

from .queries import (
    contributor_articles,
    editorial_articles,
    public_articles,
    public_categories,
    public_divisions,
)


ARTICLES_PER_PAGE = 12


def _article_list(request, queryset, *, division=None, category=None):
    search_query = request.GET.get("q", "").strip()

    if search_query:
        queryset = queryset.filter(
            Q(title__icontains=search_query) | Q(summary__icontains=search_query)
        )

    paginator = Paginator(queryset, ARTICLES_PER_PAGE)
    page_obj = paginator.get_page(request.GET.get("page"))

    context = {
        "page_obj": page_obj,
        "articles": page_obj.object_list,
        "divisions": public_divisions(),
        "selected_division": division,
        "selected_category": category,
        "categories": (
            public_categories(division=division)
            if division
            else Category.objects.none()
        ),
        "search_query": search_query,
    }

    return render(request, "publishing/article_list.html", context)


def article_list(request):
    return _article_list(
        request,
        public_articles(),
    )


def article_list_by_division(request, division_slug):
    division = get_object_or_404(
        public_divisions(),
        slug=division_slug,
    )

    return _article_list(
        request,
        public_articles().filter(division=division),
        division=division,
    )


def article_list_by_category(request, division_slug, category_slug):
    division = get_object_or_404(
        public_divisions(),
        slug=division_slug,
    )

    category = get_object_or_404(
        public_categories(division=division),
        slug=category_slug,
    )

    return _article_list(
        request,
        public_articles().filter(
            division=division,
            category=category,
        ),
        division=division,
        category=category,
    )


def article_detail(request, slug):
    article = get_object_or_404(
        public_articles(),
        slug=slug,
    )

    return render(
        request,
        "publishing/article_detail.html",
        {"article": article},
    )


@login_required
def contributor_dashboard(request):
    queryset = contributor_articles(actor=request.user)

    status_counts = {
        row["status"]: row["total"]
        for row in queryset.order_by().values("status").annotate(total=Count("pk"))
    }

    status_summary = [
        {
            "value": value,
            "label": label,
            "count": status_counts.get(value, 0),
        }
        for value, label in Article.Status.choices
    ]

    paginator = Paginator(queryset, 15)
    page_obj = paginator.get_page(request.GET.get("page"))

    dashboard_metrics = [
        {
            "label": "Total articles",
            "count": paginator.count,
            "key": "total",
        },
        {
            "label": "Drafts",
            "count": status_counts.get(Article.Status.DRAFT, 0),
            "key": "draft",
        },
        {
            "label": "In review",
            "count": status_counts.get(Article.Status.IN_REVIEW, 0),
            "key": "in-review",
        },
        {
            "label": "Needs attention",
            "count": (
                status_counts.get(Article.Status.REVISION_REQUESTED, 0)
                + status_counts.get(Article.Status.REJECTED, 0)
            ),
            "key": "attention",
        },
    ]

    active_editorial_assignments = EditorialAssignment.objects.filter(
        profile__user=request.user,
        revoked_at__isnull=True,
        division__is_active=True,
    )

    has_editorial_assignment = active_editorial_assignments.exists()

    is_division_editor = active_editorial_assignments.filter(
        role=EditorialAssignment.Role.DIVISION_EDITOR,
    ).exists()

    is_governance_administrator = has_active_governance_role(
        request.user,
        GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR,
    )

    return render(
        request,
        "publishing/workspace/dashboard.html",
        {
            "articles": page_obj.object_list,
            "page_obj": page_obj,
            "total_articles": paginator.count,
            "status_summary": status_summary,
            "dashboard_metrics": dashboard_metrics,
            "has_editorial_assignment": has_editorial_assignment,
            "can_administer_editorial": (
                is_division_editor or is_governance_administrator
            ),
        },
    )


@login_required
def editorial_administration(request):
    # is_superuser = request.user.is_superuser

    is_governance_administrator = has_active_governance_role(
        request.user,
        GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR,
    )

    editor_divisions = EditorialAssignment.objects.filter(
        profile__user=request.user,
        role=EditorialAssignment.Role.DIVISION_EDITOR,
        revoked_at__isnull=True,
        division__is_active=True,
    ).values_list("division_id", flat=True)

    if is_governance_administrator:
        divisions = EditorialDivision.objects.filter(is_active=True)
    else:
        divisions = EditorialDivision.objects.filter(
            pk__in=editor_divisions,
            is_active=True,
        )

    if not is_governance_administrator and not divisions.exists():
        messages.error(
            request,
            "You do not have permission to administer editorial assignments.",
        )
        return redirect("publishing_workspace:dashboard")

    if request.method == "POST":
        action = request.POST.get("action")

        if action == "assign":
            form = EditorialAssignmentForm(
                request.POST,
                actor=request.user,
            )

            if form.is_valid():
                try:
                    assign_editorial_assignment(
                        actor=request.user,
                        profile=form.cleaned_data["profile"],
                        division=form.cleaned_data["division"],
                        role=form.cleaned_data["role"],
                    )
                except ValidationError as exc:
                    form.add_error(None, exc)
                else:
                    messages.success(
                        request,
                        "Editorial appointment created successfully.",
                    )
                    return redirect("publishing_workspace:editorial-administration")

        elif action == "revoke":
            assignment = get_object_or_404(
                EditorialAssignment,
                pk=request.POST.get("assignment_id"),
                division__in=divisions,
            )

            try:
                revoke_editorial_assignment(
                    actor=request.user,
                    assignment=assignment,
                )
            except ValidationError as exc:
                messages.error(request, " ".join(exc.messages))
            else:
                messages.success(
                    request,
                    "Editorial appointment revoked. Its history has been retained.",
                )

            return redirect("publishing_workspace:editorial-administration")

        else:
            messages.error(request, "Unknown administration action.")
            return redirect("publishing_workspace:editorial-administration")
    else:
        form = EditorialAssignmentForm(actor=request.user)

    assignments = (
        EditorialAssignment.objects.filter(division__in=divisions)
        .select_related(
            "profile",
            "profile__user",
            "division",
            "assigned_by",
            "revoked_by",
        )
        .order_by("division__display_order", "division__name", "-created_at")
    )

    return render(
        request,
        "publishing/workspace/editorial_administration.html",
        {
            "form": form,
            "divisions": divisions,
            "assignments": assignments,
            "is_governance_administrator": is_governance_administrator,
        },
    )


@login_required
def editorial_desk(request):
    queryset = editorial_articles(actor=request.user)

    current_assignments = ArticleReviewAssignment.objects.filter(
        article_id=OuterRef("pk"),
        review_round=OuterRef("current_review_round"),
    )

    queryset = queryset.annotate(has_current_assignment=Exists(current_assignments))

    is_editorial_manager = EditorialAssignment.objects.filter(
        profile__user=request.user,
        role=EditorialAssignment.Role.DIVISION_EDITOR,
        revoked_at__isnull=True,
        division__is_active=True,
    ).exists()

    is_governance_administrator = has_active_governance_role(
        request.user,
        GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR,
    )

    metrics = [
        {
            "label": "Awaiting assignment",
            "count": (
                queryset.filter(
                    status=Article.Status.IN_REVIEW,
                    has_current_assignment=False,
                ).count()
                if is_editorial_manager
                else 0
            ),
        },
        {
            "label": "Under review",
            "count": queryset.filter(
                status=Article.Status.IN_REVIEW,
                has_current_assignment=True,
            ).count(),
        },
        {
            "label": "Revision requested",
            "count": queryset.filter(status=Article.Status.REVISION_REQUESTED).count(),
        },
        {
            "label": "Approved",
            "count": queryset.filter(status=Article.Status.APPROVED).count(),
        },
        {
            "label": "Published",
            "count": queryset.filter(status=Article.Status.PUBLISHED).count(),
        },
        {
            "label": "Rejected",
            "count": queryset.filter(status=Article.Status.REJECTED).count(),
        },
    ]

    paginator = Paginator(queryset, 15)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "publishing/workspace/editorial_desk.html",
        {
            "articles": page_obj.object_list,
            "page_obj": page_obj,
            "total_articles": paginator.count,
            "metrics": metrics,
            "is_editorial_manager": is_editorial_manager,
            "can_administer_editorial": (
                is_editorial_manager or is_governance_administrator
            ),
        },
    )


@login_required
def editorial_article(request, article_id):
    editorial_queryset = editorial_articles(actor=request.user)
    contributor_queryset = contributor_articles(actor=request.user)

    is_editorial_participant = editorial_queryset.filter(
        pk=article_id,
    ).exists()

    article = get_object_or_404(
        Article.objects.filter(
            Q(pk__in=editorial_queryset) | Q(pk__in=contributor_queryset)
        ),
        pk=article_id,
    )

    # Contributors may read their own authorized submissions and feedback.
    # They must not gain access to editorial POST actions.
    if request.method == "POST" and not is_editorial_participant:
        raise Http404

    is_division_editor = EditorialAssignment.objects.filter(
        profile__user=request.user,
        division=article.division,
        role=EditorialAssignment.Role.DIVISION_EDITOR,
        revoked_at__isnull=True,
        division__is_active=True,
    ).exists()

    current_assignment = (
        ArticleReviewAssignment.objects.filter(
            article=article,
            review_round=article.current_review_round,
        )
        .select_related(
            "reviewer",
            "reviewer__user",
        )
        .first()
    )

    is_assigned_reviewer = (
        current_assignment is not None
        and current_assignment.reviewer.user_id == request.user.pk
    )

    action = request.POST.get("action") if request.method == "POST" else None

    assignment_form = ReviewerAssignmentForm(
        request.POST if action == "assign_reviewer" else None,
        division=article.division,
        article_author=article.author,
    )

    review_form = ArticleReviewForm(
        request.POST if action == "submit_review" else None,
    )

    return_form = ArticleReturnForRevisionForm(
        request.POST if action == "return_for_revision" else None,
    )

    if request.method == "POST":
        if action == "assign_reviewer":
            if not is_division_editor:
                messages.error(
                    request,
                    "You cannot assign reviewers in this division.",
                )
                return redirect(
                    "publishing_workspace:editorial-article",
                    article_id=article.pk,
                )

            if article.status != Article.Status.IN_REVIEW:
                messages.error(
                    request,
                    "Only articles currently in review can be assigned.",
                )
                return redirect(
                    "publishing_workspace:editorial-article",
                    article_id=article.pk,
                )

            if current_assignment is not None:
                messages.error(
                    request,
                    "This review round already has an assigned reviewer.",
                )
                return redirect(
                    "publishing_workspace:editorial-article",
                    article_id=article.pk,
                )

            if assignment_form.is_valid():
                try:
                    assign_article_reviewer(
                        article=article,
                        reviewer=assignment_form.cleaned_data["reviewer"],
                        actor=request.user,
                    )
                except ValidationError as exc:
                    assignment_form.add_error(None, exc)
                except IntegrityError:
                    assignment_form.add_error(
                        None,
                        "The reviewer could not be assigned. "
                        "This review round may already have an assignment.",
                    )
                else:
                    messages.success(request, "Reviewer assigned successfully.")
                    return redirect(
                        "publishing_workspace:editorial-article",
                        article_id=article.pk,
                    )

        elif action == "submit_review":
            if not is_assigned_reviewer:
                messages.error(
                    request,
                    "Only the reviewer assigned to this round can submit a decision.",
                )
                return redirect(
                    "publishing_workspace:editorial-article",
                    article_id=article.pk,
                )

            if article.status != Article.Status.IN_REVIEW:
                messages.error(
                    request,
                    "This article is no longer awaiting a review decision.",
                )
                return redirect(
                    "publishing_workspace:editorial-article",
                    article_id=article.pk,
                )

            if review_form.is_valid():
                try:
                    submit_article_review(
                        article=article,
                        decision=review_form.cleaned_data["decision"],
                        feedback=review_form.cleaned_data["feedback"],
                        actor=request.user,
                    )
                except ValidationError as exc:
                    review_form.add_error(None, exc)
                except IntegrityError:
                    review_form.add_error(
                        None,
                        "A review decision has already been recorded for this round.",
                    )
                else:
                    messages.success(request, "Review decision recorded.")
                    return redirect(
                        "publishing_workspace:editorial-article",
                        article_id=article.pk,
                    )

        elif action == "return_for_revision":
            if not is_division_editor:
                messages.error(
                    request,
                    "Only a Division Editor for this division may return "
                    "a rejected article for revision.",
                )
                return redirect(
                    "publishing_workspace:editorial-article",
                    article_id=article.pk,
                )

            if article.status != Article.Status.REJECTED:
                messages.error(
                    request,
                    "Only rejected articles can be returned for revision.",
                )
                return redirect(
                    "publishing_workspace:editorial-article",
                    article_id=article.pk,
                )

            if return_form.is_valid():
                try:
                    return_rejected_article_for_revision(
                        article=article,
                        actor=request.user,
                        note=return_form.cleaned_data["note"],
                    )
                except ValidationError as exc:
                    return_form.add_error(None, exc)
                except IntegrityError:
                    return_form.add_error(
                        None,
                        "The article could not be returned because of a data conflict.",
                    )
                else:
                    messages.success(
                        request,
                        "The rejected article has been returned to its author "
                        "for revision. Its original review decision remains on record.",
                    )
                    return redirect(
                        "publishing_workspace:editorial-article",
                        article_id=article.pk,
                    )

        elif action == "publish":
            if not is_division_editor:
                messages.error(
                    request,
                    "You do not have publication authority in this division.",
                )
            else:
                try:
                    publish_article(
                        article=article,
                        actor=request.user,
                    )
                except ValidationError as exc:
                    messages.error(request, " ".join(exc.messages))
                except IntegrityError:
                    messages.error(
                        request,
                        "The article could not be published because of a data conflict.",
                    )
                else:
                    messages.success(request, "Article published successfully.")
                    return redirect(
                        "publishing_workspace:editorial-article",
                        article_id=article.pk,
                    )

        else:
            messages.error(request, "Unrecognized editorial action.")
            return redirect(
                "publishing_workspace:editorial-article",
                article_id=article.pk,
            )

    can_publish = (
        is_division_editor
        and article.status == Article.Status.APPROVED
        and article.author.user_id != request.user.pk
        and not ArticleReview.objects.filter(
            article=article,
            reviewer__user=request.user,
        ).exists()
    )

    return render(
        request,
        "publishing/workspace/editorial_article.html",
        {
            "article": article,
            "current_assignment": current_assignment,
            "reviews": article.reviews.select_related(
                "reviewer",
                "reviewer__user",
            ).all(),
            "is_division_editor": is_division_editor,
            "is_assigned_reviewer": is_assigned_reviewer,
            "can_assign_reviewer": (
                is_division_editor
                and article.status == Article.Status.IN_REVIEW
                and current_assignment is None
            ),
            "can_review": (
                is_assigned_reviewer and article.status == Article.Status.IN_REVIEW
            ),
            "can_publish": can_publish,
            "assignment_form": assignment_form,
            "review_form": review_form,
            "return_form": return_form,
            "can_return_for_revision": (
                is_division_editor and article.status == Article.Status.REJECTED
            ),
            "revisions": article.revisions.select_related(
                "created_by",
                "created_by__user",
                "division",
                "category",
            )
            .prefetch_related("tags")
            .all(),
            "workflow_events": article.workflow_events.select_related(
                "actor",
            ).all(),
        },
    )


@login_required
def article_create(request):
    form = ArticleCreateForm(
        request.POST or None,
        user=request.user,
    )

    if request.method == "POST" and form.is_valid():
        try:
            author = request.user.profile
        except Profile.DoesNotExist:
            form.add_error(
                None,
                "Your contributor profile must be completed before creating articles.",
            )
        else:
            data = form.cleaned_data

            title_slug = slugify(data["title"])[:160] or "article"
            slug = f"{title_slug}-{uuid4().hex[:8]}"

            try:
                article, revision = create_article(
                    actor=request.user,
                    author=author,
                    division=data["division"],
                    category=data["category"],
                    organization=data["organization"],
                    title=data["title"],
                    slug=slug,
                    summary=data["summary"],
                    body=data["body"],
                    tags=data["tags"],
                    change_summary="Initial article draft.",
                )
            except ValidationError as exc:
                form.add_error(None, exc)
            except IntegrityError:
                form.add_error(
                    None,
                    "The article could not be saved because of a data conflict. "
                    "Please try again.",
                )
            else:
                messages.success(
                    request,
                    f'"{article.title}" has been saved as a draft.',
                )
                return redirect("publishing_workspace:dashboard")

    return render(
        request,
        "publishing/workspace/editor.html",
        {
            "form": form,
            "editor_mode": "create",
        },
    )


@login_required
def article_edit(request, article_id):
    article = get_object_or_404(
        contributor_articles(actor=request.user),
        pk=article_id,
    )

    editable_statuses = {
        Article.Status.DRAFT,
        Article.Status.REVISION_REQUESTED,
    }

    if article.status not in editable_statuses:
        messages.error(
            request,
            "This article is not currently available for editing.",
        )
        return redirect("publishing_workspace:dashboard")

    initial = {
        "title": article.title,
        "division": article.division,
        "category": article.category,
        "organization": article.organization,
        "summary": article.summary,
        "body": article.body,
        "tags": article.tags.all(),
    }

    form = ArticleCreateForm(
        request.POST or None,
        user=request.user,
        initial=initial,
    )

    # Organizational attribution is established at creation.
    # This editing service does not support transferring ownership.
    form.fields["organization"].disabled = True

    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        submit_for_review = request.POST.get("action") == "submit_for_review"

        try:
            # Saving and submission form one operation.
            # If submission fails, the content update is rolled back too.
            with transaction.atomic():
                updated_article, revision = save_article(
                    article=article,
                    actor=request.user,
                    title=data["title"],
                    slug=article.slug,
                    division=data["division"],
                    category=data["category"],
                    summary=data["summary"],
                    body=data["body"],
                    tags=data["tags"],
                    change_summary="Contributor article update.",
                )

                if submit_for_review:
                    updated_article = submit_article_for_review(
                        article=updated_article,
                        actor=request.user,
                    )

        except ValidationError as exc:
            form.add_error(None, exc)

        except IntegrityError:
            form.add_error(
                None,
                "The article could not be saved because of a data conflict. "
                "Please try again.",
            )

        else:
            if submit_for_review:
                messages.success(
                    request,
                    "Your article has been submitted for editorial review.",
                )
                return redirect(
                    "publishing_workspace:dashboard",
                )

            if revision:
                messages.success(
                    request,
                    "Your article changes have been saved as a new revision.",
                )
            else:
                messages.info(
                    request,
                    "No changes were necessary. Your draft is up to date.",
                )

            return redirect(
                "publishing_workspace:edit",
                article_id=updated_article.pk,
            )

    return render(
        request,
        "publishing/workspace/editor.html",
        {
            "form": form,
            "editor_mode": "edit",
            "article": article,
        },
    )
