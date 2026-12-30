from django.shortcuts import render, redirect
from django.http import HttpResponse
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q, Count
from django.contrib.auth import authenticate, login, logout
from django.views.decorators.http import require_POST
from django.utils.http import url_has_allowed_host_and_scheme
from django.db import transaction
from django.core.paginator import Paginator
from profiles.models import Profile

from governance.models import GovernanceAssignment
from organizations.models import Membership
from publishing.models import Article, EditorialAssignment
from publishing.queries import contributor_articles, editorial_articles
from .models import Room, Topic, Message, User
from .forms import RoomForm, UserForm, NewUserCreationForm, LoginForm


def _safe_auth_redirect(request):
    redirect_to = request.POST.get("next") or request.GET.get("next")

    if redirect_to and url_has_allowed_host_and_scheme(
        url=redirect_to,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(redirect_to)

    return redirect("workspace")


def loginPage(request):
    if request.user.is_authenticated:
        return _safe_auth_redirect(request)

    form = LoginForm(request.POST or None)

    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"].strip().lower()
        password = form.cleaned_data["password"]

        user = authenticate(
            request,
            email=email,
            password=password,
        )

        if user is not None:
            login(request, user)
            return _safe_auth_redirect(request)

        form.add_error(None, "Email or password is incorrect.")

    return render(
        request,
        "base/login.html",
        {
            "form": form,
            "next": request.POST.get("next") or request.GET.get("next", ""),
        },
    )


@require_POST
def logoutUser(request):
    logout(request)
    return redirect("home")


def registerPage(request):
    if request.user.is_authenticated:
        return redirect("workspace")

    form = NewUserCreationForm(request.POST or None)

    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            user = form.save()

            Profile.objects.create(
                user=user,
                display_name=user.name,
                is_public=False,
            )

        login(request, user)
        return redirect("workspace")

    return render(
        request,
        "base/register.html",
        {
            "form": form,
        },
    )


@login_required(login_url="/login/")
def home(request):
    search_query = request.GET.get("q", "").strip()

    # Community notebooks remain available from My Freedum.
    rooms = (
        Room.objects.select_related("host", "topic")
        .filter(
            Q(topic__name__icontains=search_query)
            | Q(name__icontains=search_query)
            | Q(description__icontains=search_query)
        )
        .order_by("-created")
    )

    paginator = Paginator(rooms, 5)
    page_obj = paginator.get_page(request.GET.get("page"))

    # Contributor identity.
    profile = Profile.objects.filter(user=request.user).first()

    # Publishing activity is sourced from the existing authorization query.
    articles = contributor_articles(actor=request.user)

    article_status_counts = {
        row["status"]: row["total"]
        for row in articles.order_by().values("status").annotate(total=Count("pk"))
    }

    article_status_summary = [
        {
            "value": status,
            "label": label,
            "count": article_status_counts.get(status, 0),
        }
        for status, label in Article.Status.choices
    ]

    recent_articles = articles[:5]

    # Editorial work is sourced from the existing editorial access query.
    editorial_queryset = editorial_articles(actor=request.user)

    editorial_queue_count = editorial_queryset.count()
    editorial_queue = editorial_queryset[:5]

    editorial_assignments = (
        EditorialAssignment.objects.filter(
            profile__user=request.user,
            revoked_at__isnull=True,
            division__is_active=True,
        )
        .select_related("division")
        .order_by("division__display_order", "division__name", "role")
    )

    # Organization participation.
    memberships = (
        Membership.objects.filter(user=request.user)
        .exclude(status=Membership.Status.REMOVED)
        .select_related("organization")
        .order_by("organization__name")
    )

    membership_count = memberships.count()

    membership_status_counts = {
        row["status"]: row["total"]
        for row in memberships.order_by().values("status").annotate(total=Count("pk"))
    }

    membership_status_summary = [
        {
            "value": status,
            "label": label,
            "count": membership_status_counts.get(status, 0),
        }
        for status, label in Membership.Status.choices
        if status != Membership.Status.REMOVED
    ]

    # Institutional appointments are separate from organization roles
    # and editorial assignments.
    governance_assignments = GovernanceAssignment.objects.filter(
        user=request.user,
        revoked_at__isnull=True,
    ).order_by("role")

    # Recent community activity authored by this member.
    recent_messages = (
        Message.objects.filter(user=request.user)
        .select_related("room", "room__topic")
        .order_by("-created")[:5]
    )

    context = {
        "profile": profile,
        "rooms": page_obj,
        "page_obj": page_obj,
        "room_count": paginator.count,
        "topic_count": Topic.objects.count(),
        "topics": Topic.objects.order_by("name")[:8],
        "search_query": search_query,
        "article_count": articles.count(),
        "article_status_summary": article_status_summary,
        "recent_articles": recent_articles,
        "editorial_queue_count": editorial_queue_count,
        "editorial_queue": editorial_queue,
        "editorial_assignments": editorial_assignments,
        "membership_count": membership_count,
        "memberships": memberships[:8],
        "membership_status_summary": membership_status_summary,
        "governance_assignments": governance_assignments,
        "can_access_governance": governance_assignments.exists(),
        "recent_messages": recent_messages,
    }

    return render(request, "base/home.html", context)


def room(request, pk):
    room = Room.objects.get(id=pk)
    room_messages = room.message_set.all()
    participants = room.participants.all()

    if request.method == "POST":
        message = Message.objects.create(
            user=request.user,
            room=room,
            body=request.POST.get("body"),
        )
        room.participants.add(request.user)
        return redirect("room", pk=room.id)

    context = {
        "room": room,
        "room_messages": room_messages,
        "participants": participants,
    }
    return render(request, "base/room.html", context)


def userProfile(request, pk):
    user = User.objects.get(id=pk)
    rooms = user.room_set.all()
    room_messages = user.message_set.all()
    topics = Topic.objects.all()
    content = {
        "user": user,
        "rooms": rooms,
        "room_messages": room_messages,
        "topics": topics,
    }
    return render(request, "base/profile.html", content)


@login_required(login_url="/login")
def createRoom(request):
    form = RoomForm()
    topics = Topic.objects.all()

    if request.method == "POST":
        topic_name = request.POST.get("topic")
        topic, created = Topic.objects.get_or_create(name=topic_name)

        Room.objects.create(
            host=request.user,
            topic=topic,
            name=request.POST.get("name"),
            description=request.POST.get("description"),
        )

        return redirect("home")

    context = {"form": form, "topics": topics}
    return render(request, "base/workspace.html", context)


@login_required(login_url="/login")
def updateRoom(request, pk):
    room = Room.objects.get(id=pk)
    form = RoomForm(instance=room)
    topics = Topic.objects.all()
    if request.user != room.host:
        return HttpResponse("You're not allowed here")

    if request.method == "POST":
        topic_name = request.POST.get("topic")
        topic, created = Topic.objects.get_or_create(name=topic_name)
        room.name = request.POST.get("name")
        room.topic = topic
        room.description = request.POST.get("description")
        room.save()
        return redirect("home")

    context = {"form": form, "topics": topics, "room": room}
    return render(request, "base/workspace.html", context)


@login_required(login_url="/login")
def deleteRoom(request, pk):
    room = Room.objects.get(id=pk)

    if request.user != room.host:
        return HttpResponse("You're not allowed here")

    if request.method == "POST":
        room.delete()
        return redirect("home")

    return render(request, "base/workspace.html", {"obj": room})


@login_required(login_url="/login")
def deleteMessage(request, pk):
    message = Message.objects.get(id=pk)

    if request.user != message.user:
        return HttpResponse("You're not allowed here")

    if request.method == "POST":
        message.delete()
        return redirect("home")

    return render(request, "base/workspace.html", {"obj": message})


@login_required(login_url="/login")
def updateUser(request):
    user = request.user
    form = UserForm(instance=user)

    if request.method == "POST":
        form = UserForm(request.POST, request.FILES, instance=user)

        if form.is_valid():
            form.save()
            return redirect("user-profile", pk=user.id)

    return render(request, "base/update_user.html", {"form": form})


def topicsPage(request):
    q = request.GET.get("q") if request.GET.get("q") != None else ""
    topics = Topic.objects.filter(name__icontains=q)
    return render(request, "base/topics.html", {"topics": topics})


def activitiesPage(request):
    room_messages = Message.objects.all()
    return render(request, "base/activity.html", {"room_messages": room_messages})
