from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.contrib import messages
from django.db import transaction

from publishing.queries import public_articles

from .forms import ProfileForm, AccountSettingsForm
from .models import Profile


def _get_or_create_profile(user):
    """
    Return the authenticated user's canonical contributor profile.

    The fallback supports older accounts that may not have received
    a profile during registration or the historical backfill.
    """
    profile, _ = Profile.objects.get_or_create(
        user=user,
        defaults={
            "display_name": user.name or user.get_username(),
            "is_public": False,
        },
    )
    return profile


@login_required
def edit_profile(request):
    profile = _get_or_create_profile(request.user)

    if request.method == "POST":
        form = ProfileForm(request.POST, instance=profile)

        if form.is_valid():
            form.save()
            return redirect("profiles:edit")
    else:
        form = ProfileForm(instance=profile)

    return render(
        request,
        "profiles/edit.html",
        {
            "form": form,
            "profile": profile,
        },
    )


def public_contributor_detail(request, username):
    profile = get_object_or_404(
        Profile.objects.select_related("user"),
        user__username__iexact=username,
        is_public=True,
    )

    articles = (
        public_articles()
        .filter(author=profile)
        .order_by("-published_at", "-created_at")
    )

    return render(
        request,
        "profiles/detail.html",
        {
            "profile": profile,
            "articles": articles,
        },
    )


@login_required
def account_settings(request):
    profile = _get_or_create_profile(request.user)

    profile_form = ProfileForm(instance=profile)
    account_form = AccountSettingsForm(instance=request.user)

    if request.method == "POST":

        # Contributor profile.
        if "save_profile" in request.POST:

            profile_form = ProfileForm(
                request.POST,
                instance=profile,
            )

            if profile_form.is_valid():
                with transaction.atomic():
                    profile = profile_form.save()

                    # Keep the legacy community identity fields
                    # synchronized with the canonical contributor profile.
                    user = request.user
                    user.name = profile.display_name[:50]
                    user.bio = profile.biography[:250]

                    user.save(update_fields=["name", "bio"])

                messages.success(
                    request,
                    "Your contributor profile has been updated.",
                )

                return redirect("profiles:settings")

        # Account information.
        elif "save_account" in request.POST:

            account_form = AccountSettingsForm(
                request.POST,
                request.FILES,
                instance=request.user,
            )

            if account_form.is_valid():
                account_form.save()

                messages.success(
                    request,
                    "Your account information has been updated.",
                )

                return redirect("profiles:settings")

    return render(
        request,
        "profiles/settings.html",
        {
            "profile": profile,
            "profile_form": profile_form,
            "account_form": account_form,
        },
    )


@login_required
def edit_profile(request):
    """
    Compatibility redirect for the retired profile editor.
    """
    return redirect("profiles:settings")
