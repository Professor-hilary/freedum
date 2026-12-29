from django.urls import path

from . import views


app_name = "publishing_workspace"

urlpatterns = [
    path("", views.contributor_dashboard, name="dashboard"),
    path("editorial/", views.editorial_desk, name="editorial"),
    path(
        "editorial/articles/<int:article_id>/",
        views.editorial_article,
        name="editorial-article",
    ),
    path(
        "editorial/administration/",
        views.editorial_administration,
        name="editorial-administration",
    ),
    path("articles/new/", views.article_create, name="create"),
    path("articles/<int:article_id>/edit/", views.article_edit, name="edit"),
]
