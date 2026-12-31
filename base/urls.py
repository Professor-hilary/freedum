from django.urls import path
from django.contrib.auth import views as auth_views
from django.urls import reverse_lazy

from .forms import (
    FreedumPasswordResetForm,
    FreedumSetPasswordForm,
)
from . import views

urlpatterns = [
    path("login/", views.loginPage, name="login"),
    path("logout/", views.logoutUser, name="logout"),
    path("register/", views.registerPage, name="register"),
    path("workspace/", views.home, name="workspace"),
    path("room/<str:pk>/", views.room, name="room"),
    path("profile/<str:pk>/", views.userProfile, name="user-profile"),
    path("community/", views.community, name="community"),
    path("community/", views.community, name="community"),
    path(
        "community/faculty/<slug:slug>/",
        views.faculty_detail,
        name="faculty-detail",
    ),
    path(
        "community/subject/<int:pk>/",
        views.topic_detail,
        name="topic-detail",
    ),
    path("create-room/", views.createRoom, name="create-room"),
    path("update-room/<str:pk>/", views.updateRoom, name="update-room"),
    path("delete-room/<str:pk>/", views.deleteRoom, name="delete-room"),
    path("delete-message/<str:pk>/", views.deleteMessage, name="delete-message"),
    path("update-user/", views.updateUser, name="update-user"),
    path("topics/", views.topicsPage, name="topics"),
    path("activities/", views.activitiesPage, name="activities"),
    path(
        "password-reset/",
        auth_views.PasswordResetView.as_view(
            form_class=FreedumPasswordResetForm,
            template_name="base/password_reset_form.html",
            email_template_name="base/emails/password_reset_email.txt",
            html_email_template_name="base/emails/password_reset_email.html",
            subject_template_name="base/emails/password_reset_subject.txt",
            success_url=reverse_lazy("password_reset_done"),
        ),
        name="password_reset",
    ),
    path(
        "password-reset/done/",
        auth_views.PasswordResetDoneView.as_view(
            template_name="base/password_reset_done.html",
        ),
        name="password_reset_done",
    ),
    path(
        "reset/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(
            template_name="base/password_reset_confirm.html",
            success_url=reverse_lazy("password_reset_complete"),
            post_reset_login=False,
            form_class=FreedumSetPasswordForm,
        ),
        name="password_reset_confirm",
    ),
    path(
        "reset/complete/",
        auth_views.PasswordResetCompleteView.as_view(
            template_name="base/password_reset_complete.html",
        ),
        name="password_reset_complete",
    ),
]
