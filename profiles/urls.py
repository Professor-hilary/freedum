from django.urls import path

from . import views


app_name = "profiles"

urlpatterns = [
    path(
        "account/settings/",
        views.account_settings,
        name="settings",
    ),
    path(
        "account/profile/",
        views.edit_profile,
        name="edit",
    ),
    path(
        "contributors/<str:username>/",
        views.public_contributor_detail,
        name="public_detail",
    ),
]
