from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from publishing.queries import public_articles

from .forms import (
    MemberInviteForm,
    OrganizationCreateForm,
    OrganizationProfileForm,
)
from .models import Membership, Organization
from .services import (
    activate_membership,
    change_membership_role,
    create_organization,
    invite_member,
    remove_membership,
    request_organization_verification,
    suspend_membership,
    transfer_ownership,
    update_organization_profile,
)


User = get_user_model()

MANAGER_ROLES = (
    Membership.Role.OWNER,
    Membership.Role.ADMINISTRATOR,
)


def organization_directory(request):
    organizations = Organization.objects.filter(
        is_public=True,
    ).order_by("name")

    query = request.GET.get("q", "").strip()

    if query:
        organizations = organizations.filter(
            Q(name__icontains=query)
            | Q(description__icontains=query)
            | Q(location__icontains=query)
        )

    return render(
        request,
        "organizations/directory.html",
        {
            "organizations": organizations,
            "search_query": query,
        },
    )


def public_organization_detail(request, slug):
    organization = get_object_or_404(
        Organization,
        slug=slug,
        is_public=True,
    )

    articles = public_articles().filter(
        organization=organization,
    )

    return render(
        request,
        "organizations/detail.html",
        {
            "organization": organization,
            "articles": articles,
        },
    )


@login_required
def organization_dashboard(request):
    memberships = (
        Membership.objects.filter(user=request.user)
        .exclude(status=Membership.Status.REMOVED)
        .select_related("organization")
        .order_by("organization__name")
    )

    return render(
        request,
        "organizations/dashboard.html",
        {
            "memberships": memberships,
            "form": OrganizationCreateForm(),
        },
    )


@login_required
@require_POST
def organization_create(request):
    form = OrganizationCreateForm(request.POST)

    if not form.is_valid():
        memberships = (
            Membership.objects.filter(user=request.user)
            .exclude(status=Membership.Status.REMOVED)
            .select_related("organization")
        )
        return render(
            request,
            "organizations/dashboard.html",
            {
                "memberships": memberships,
                "form": form,
            },
        )

    try:
        organization = create_organization(
            created_by=request.user,
            **form.cleaned_data,
        )
    except (ValidationError, ValueError) as exc:
        form.add_error(None, exc)
        memberships = (
            Membership.objects.filter(user=request.user)
            .exclude(status=Membership.Status.REMOVED)
            .select_related("organization")
        )
        return render(
            request,
            "organizations/dashboard.html",
            {
                "memberships": memberships,
                "form": form,
            },
        )

    messages.success(request, "Organization created successfully.")
    return redirect(
        "organizations:workspace",
        slug=organization.slug,
    )


@login_required
def organization_workspace(request, slug):
    organization = get_object_or_404(Organization, slug=slug)

    membership = get_object_or_404(
        Membership,
        organization=organization,
        user=request.user,
        status=Membership.Status.ACTIVE,
    )

    can_manage = membership.role in MANAGER_ROLES

    articles = public_articles().filter(
        organization=organization,
    )

    context = {
        "organization": organization,
        "membership": membership,
        "can_manage": can_manage,
        "articles": articles,
    }

    if can_manage:
        context.update(
            {
                "profile_form": OrganizationProfileForm(
                    instance=organization,
                ),
                "invite_form": MemberInviteForm(),
                "memberships": organization.memberships.select_related(
                    "user",
                    "removed_by",
                ).all(),
            }
        )

    return render(
        request,
        "organizations/workspace.html",
        context,
    )


@login_required
@require_POST
def organization_update(request, slug):
    organization = get_object_or_404(Organization, slug=slug)

    membership = get_object_or_404(
        Membership,
        organization=organization,
        user=request.user,
        status=Membership.Status.ACTIVE,
        role__in=MANAGER_ROLES,
    )

    form = OrganizationProfileForm(
        request.POST,
        instance=organization,
    )

    if form.is_valid():
        try:
            update_organization_profile(
                organization=organization,
                actor=request.user,
                **form.cleaned_data,
            )
            messages.success(request, "Organization details updated.")
        except (PermissionError, ValueError, ValidationError) as exc:
            messages.error(request, str(exc))
    else:
        messages.error(request, "Please correct the organization details.")

    return redirect(
        "organizations:workspace",
        slug=organization.slug,
    )


@login_required
@require_POST
def organization_invite_member(request, slug):
    organization = get_object_or_404(Organization, slug=slug)

    get_object_or_404(
        Membership,
        organization=organization,
        user=request.user,
        status=Membership.Status.ACTIVE,
        role__in=MANAGER_ROLES,
    )

    form = MemberInviteForm(request.POST)

    if not form.is_valid():
        messages.error(request, "Enter a valid email address.")
        return redirect("organizations:workspace", slug=slug)

    user = User.objects.filter(
        email__iexact=form.cleaned_data["email"],
    ).first()

    if user is None:
        messages.error(
            request,
            "No Freedum account was found with that email address.",
        )
        return redirect("organizations:workspace", slug=slug)

    try:
        invite_member(
            organization=organization,
            actor=request.user,
            user=user,
        )
        messages.success(request, "Membership invitation created.")
    except (PermissionError, ValueError) as exc:
        messages.error(request, str(exc))

    return redirect("organizations:workspace", slug=slug)


@login_required
@require_POST
def organization_membership_action(request, slug, membership_id):
    organization = get_object_or_404(Organization, slug=slug)

    get_object_or_404(
        Membership,
        organization=organization,
        user=request.user,
        status=Membership.Status.ACTIVE,
        role__in=MANAGER_ROLES,
    )

    target = get_object_or_404(
        Membership,
        organization=organization,
        pk=membership_id,
    )

    action = request.POST.get("action")

    try:
        if action == "activate":
            activate_membership(
                organization=organization,
                actor=request.user,
                user=target.user,
            )

        elif action == "suspend":
            suspend_membership(
                organization=organization,
                actor=request.user,
                user=target.user,
            )

        elif action == "remove":
            remove_membership(
                organization=organization,
                actor=request.user,
                user=target.user,
            )

        elif action == "role":
            change_membership_role(
                organization=organization,
                actor=request.user,
                user=target.user,
                new_role=request.POST.get("role"),
            )

        elif action == "transfer":
            transfer_ownership(
                organization=organization,
                actor=request.user,
                new_owner=target.user,
            )

        else:
            messages.error(request, "Invalid membership action.")
            return redirect("organizations:workspace", slug=slug)

        messages.success(request, "Membership updated.")

    except (PermissionError, ValueError) as exc:
        messages.error(request, str(exc))

    return redirect("organizations:workspace", slug=slug)


@login_required
@require_POST
def organization_request_verification(request, slug):
    organization = get_object_or_404(Organization, slug=slug)

    try:
        request_organization_verification(
            organization=organization,
            actor=request.user,
            notes=request.POST.get("notes", "").strip(),
        )
        messages.success(request, "Verification request submitted.")
    except (PermissionError, ValueError) as exc:
        messages.error(request, str(exc))

    return redirect("organizations:workspace", slug=slug)
