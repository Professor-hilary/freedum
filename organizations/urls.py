from django.urls import path

from . import views


app_name = "organizations"

urlpatterns = [
    path("", views.organization_directory, name="directory"),
    path("workspace/", views.organization_dashboard, name="dashboard"),
    path("create/", views.organization_create, name="create"),
    path("<slug:slug>/", views.public_organization_detail, name="detail"),
    path(
        "<slug:slug>/workspace/",
        views.organization_workspace,
        name="workspace",
    ),
    path(
        "<slug:slug>/update/",
        views.organization_update,
        name="update",
    ),
    path(
        "<slug:slug>/invite/",
        views.organization_invite_member,
        name="invite",
    ),
    path(
        "<slug:slug>/members/<int:membership_id>/action/",
        views.organization_membership_action,
        name="membership-action",
    ),
    path(
        "<slug:slug>/verification/",
        views.organization_request_verification,
        name="verification",
    ),
]
