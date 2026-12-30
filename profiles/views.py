from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from publishing.queries import public_articles

from .forms import ProfileForm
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
