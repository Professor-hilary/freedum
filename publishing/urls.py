
from django.urls import path

from . import views


app_name = "publishing"

urlpatterns = [
    path(
        "",
        views.article_list,
        name="article-list",
    ),
    path(
        "divisions/<slug:division_slug>/",
        views.article_list_by_division,
        name="division",
    ),
    path(
        "divisions/<slug:division_slug>/categories/<slug:category_slug>/",
        views.article_list_by_category,
        name="category",
    ),
    path(
        "articles/<slug:slug>/",
        views.article_detail,
        name="article-detail",
    ),
]
