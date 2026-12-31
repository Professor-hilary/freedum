from django.shortcuts import render, redirect, get_object_or_404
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
from taxonomy.models import NotebookFaculty
from .models import Room, Topic, Message, User
from .forms import RoomForm, NewUserCreationForm, LoginForm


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


def community(request):
    search_query = request.GET.get("q", "").strip()

    faculties = (
        NotebookFaculty.objects.filter(is_active=True)
        .annotate(
            subject_count=Count("topics", distinct=True),
            notebook_count=Count("topics__room", distinct=True),
        )
        .order_by("display_order", "name", "pk")
    )

    if search_query:
        faculties = faculties.filter(
            Q(name__icontains=search_query)
            | Q(description__icontains=search_query)
            | Q(topics__name__icontains=search_query)
            | Q(topics__room__name__icontains=search_query)
            | Q(topics__room__description__icontains=search_query)
        ).distinct()

    paginator = Paginator(faculties, 12)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "base/community.html",
        {
            "faculties": page_obj,
            "page_obj": page_obj,
            "search_query": search_query,
            "faculty_count": paginator.count,
            "subject_count": Topic.objects.filter(faculty__is_active=True).count(),
            "notebook_count": Room.objects.filter(
                topic__faculty__is_active=True
            ).count(),
        },
    )


def faculty_detail(request, slug):
    faculty = get_object_or_404(
        NotebookFaculty,
        slug=slug,
        is_active=True,
    )

    search_query = request.GET.get("q", "").strip()

    topics = faculty.topics.annotate(
        page_count=Count("room", distinct=True),
    ).order_by("name", "pk")

    if search_query:
        topics = topics.filter(
            Q(name__icontains=search_query)
            | Q(room__name__icontains=search_query)
            | Q(room__description__icontains=search_query)
        ).distinct()

    paginator = Paginator(topics, 12)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "base/faculty_detail.html",
        {
            "faculty": faculty,
            "topics": page_obj,
            "page_obj": page_obj,
            "search_query": search_query,
            "subject_count": paginator.count,
            "notebook_count": faculty.topics.aggregate(
                total=Count("room", distinct=True)
            )["total"],
        },
    )


def topic_detail(request, pk):
    topic = get_object_or_404(
        Topic.objects.select_related("faculty"),
        pk=pk,
        faculty__is_active=True,
    )

    search_query = request.GET.get("q", "").strip()

    rooms = topic.room_set.select_related(
        "host",
        "topic",
        "topic__faculty",
    )

    if search_query:
        rooms = rooms.filter(
            Q(name__icontains=search_query)
            | Q(description__icontains=search_query)
            | Q(host__username__icontains=search_query)
        )

    paginator = Paginator(rooms, 12)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "base/topic_detail.html",
        {
            "topic": topic,
            "rooms": page_obj,
            "page_obj": page_obj,
            "search_query": search_query,
            "notebook_count": paginator.count,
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
    notebook = get_object_or_404(
        Room.objects.select_related("host", "topic"),
        pk=pk,
    )

    if request.method == "POST":
        if not request.user.is_authenticated:
            messages.info(request, "Sign in to participate in this notebook.")
            return redirect("login")

        body = request.POST.get("body", "").strip()

        if not body:
            messages.error(request, "Your comment cannot be empty.")
        else:
            Message.objects.create(
                user=request.user,
                room=notebook,
                body=body,
            )
            notebook.participants.add(request.user)

        return redirect("room", pk=notebook.pk)

    context = {
        "room": notebook,
        "room_messages": notebook.message_set.select_related("user").all(),
        "participants": notebook.participants.all(),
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


@login_required(login_url="/login/")
def createRoom(request):
    faculties = NotebookFaculty.objects.filter(is_active=True).order_by(
        "display_order", "name"
    )

    topics = (
        Topic.objects.select_related("faculty")
        .filter(faculty__is_active=True)
        .order_by("faculty__display_order", "name")
    )

    selected_faculty = request.POST.get("faculty") or ""
    selected_topic = request.POST.get("topic_id") or ""

    if request.method == "POST":
        faculty_id = request.POST.get("faculty", "").strip()
        topic_id = request.POST.get("topic_id", "").strip()
        new_topic_name = request.POST.get("new_topic", "").strip()
        name = request.POST.get("name", "").strip()
        description = request.POST.get("description", "").strip()

        if not name:
            messages.error(request, "A notebook title is required.")

        elif not faculty_id:
            messages.error(request, "Choose a faculty for this notebook.")

        elif topic_id and new_topic_name:
            messages.error(
                request,
                "Choose an existing subject or enter a new subject, not both.",
            )

        elif not topic_id and not new_topic_name:
            messages.error(
                request,
                "Choose an existing subject or create a new one.",
            )

        else:
            faculty = get_object_or_404(
                NotebookFaculty,
                pk=faculty_id,
                is_active=True,
            )

            if topic_id:
                topic = get_object_or_404(
                    Topic,
                    pk=topic_id,
                    faculty=faculty,
                )
            else:
                topic = Topic.objects.filter(
                    faculty=faculty,
                    name__iexact=new_topic_name,
                ).first()

                if topic is None:
                    topic = Topic.objects.create(
                        faculty=faculty,
                        name=new_topic_name,
                    )

            room = Room.objects.create(
                host=request.user,
                topic=topic,
                name=name,
                description=description,
            )

            messages.success(request, "Your notebook has been created.")
            return redirect("room", pk=room.pk)

    return render(
        request,
        "base/room_form.html",
        {
            "faculties": faculties,
            "topics": topics,
            "selected_faculty": selected_faculty,
            "selected_topic": selected_topic,
            "page_title": "Create a notebook",
        },
    )


@login_required(login_url="/login/")
def updateRoom(request, pk):
    notebook = get_object_or_404(
        Room.objects.select_related("topic", "topic__faculty"),
        pk=pk,
    )

    if request.user != notebook.host:
        return HttpResponse("You're not allowed here", status=403)

    faculties = NotebookFaculty.objects.filter(is_active=True).order_by(
        "display_order", "name"
    )

    topics = (
        Topic.objects.select_related("faculty")
        .filter(faculty__is_active=True)
        .order_by("faculty__display_order", "name")
    )

    selected_faculty = request.POST.get("faculty") or (
        notebook.topic.faculty_id if notebook.topic else ""
    )

    selected_topic = request.POST.get("topic_id") or (notebook.topic_id or "")

    if request.method == "POST":
        faculty_id = request.POST.get("faculty", "").strip()
        topic_id = request.POST.get("topic_id", "").strip()
        new_topic_name = request.POST.get("new_topic", "").strip()
        name = request.POST.get("name", "").strip()
        description = request.POST.get("description", "").strip()

        if not name:
            messages.error(request, "A notebook title is required.")

        elif not faculty_id:
            messages.error(request, "Choose a faculty for this notebook.")

        elif topic_id and new_topic_name:
            messages.error(
                request,
                "Choose an existing subject or enter a new subject, not both.",
            )

        elif not topic_id and not new_topic_name:
            messages.error(
                request,
                "Choose an existing subject or create a new one.",
            )

        else:
            faculty = get_object_or_404(
                NotebookFaculty,
                pk=faculty_id,
                is_active=True,
            )

            if topic_id:
                topic = get_object_or_404(
                    Topic,
                    pk=topic_id,
                    faculty=faculty,
                )
            else:
                topic = Topic.objects.filter(
                    faculty=faculty,
                    name__iexact=new_topic_name,
                ).first()

                if topic is None:
                    topic = Topic.objects.create(
                        faculty=faculty,
                        name=new_topic_name,
                    )

            notebook.name = name
            notebook.topic = topic
            notebook.description = description
            notebook.save()

            messages.success(request, "Your notebook has been updated.")
            return redirect("room", pk=notebook.pk)

    return render(
        request,
        "base/room_form.html",
        {
            "faculties": faculties,
            "topics": topics,
            "selected_faculty": selected_faculty,
            "selected_topic": selected_topic,
            "room": notebook,
            "page_title": "Edit notebook",
        },
    )


@login_required(login_url="/login/")
def deleteRoom(request, pk):
    room = get_object_or_404(Room, pk=pk)

    if request.user != room.host:
        return HttpResponse("You're not allowed here", status=403)

    if request.method == "POST":
        room.delete()
        messages.success(request, "Notebook deleted.")
        return redirect("community")

    return render(
        request,
        "base/confirm_delete.html",
        {
            "obj": room,
            "object_type": "notebook",
        },
    )


@login_required(login_url="/login/")
def deleteMessage(request, pk):
    message = get_object_or_404(
        Message.objects.select_related("room"),
        pk=pk,
    )

    if request.user != message.user:
        return HttpResponse("You're not allowed here", status=403)

    room_id = message.room_id

    if request.method == "POST":
        message.delete()
        messages.success(request, "Comment deleted.")
        return redirect("room", pk=room_id)

    return render(
        request,
        "base/confirm_delete.html",
        {
            "obj": message,
            "object_type": "comment",
        },
    )


@login_required(login_url="/login/")
def updateUser(request):
    """
    Compatibility redirect for the retired account editor.
    """
    return redirect("profiles:settings")


# def topicsPage(request):
#     q = request.GET.get("q") if request.GET.get("q") != None else ""
#     topics = Topic.objects.filter(name__icontains=q)
#     return render(request, "base/topics.html", {"topics": topics})


def topicsPage(request):
    return redirect("community")


def activitiesPage(request):
    room_messages = Message.objects.all()
    return render(request, "base/activity.html", {"room_messages": room_messages})
