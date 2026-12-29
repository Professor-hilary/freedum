from django.shortcuts import render, redirect
from django.http import HttpResponse
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.contrib.auth import authenticate, login, logout
from django.views.decorators.http import require_POST
from django.utils.http import url_has_allowed_host_and_scheme
from django.db import transaction
from django.core.paginator import Paginator
from profiles.models import Profile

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


def home(request):
    q = request.GET.get("q") if request.GET.get("q") is not None else ""

    rooms = Room.objects.filter(
        Q(topic__name__icontains=q) | Q(name__icontains=q) | Q(description__icontains=q)
    ).order_by(
        "-created"
    )  # Sort by latest created rooms (optional)

    # Pagination: Show 5 rooms per page
    paginator = Paginator(rooms, 5)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    topics = Topic.objects.all()[:5]  # Limit topics
    room_count = rooms.count()

    # Get the most recent messages related to the query (limit for efficiency)
    room_messages = Message.objects.filter(Q(room__topic__name__icontains=q)).order_by(
        "-created"
    )[
        :10
    ]  # Limit to 10 messages

    context = {
        "rooms": page_obj,  # Use paginated rooms
        "topics": topics,
        "room_count": room_count,
        "room_messages": room_messages,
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
