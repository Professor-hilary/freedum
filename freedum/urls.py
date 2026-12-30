from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.shortcuts import render

from . import views


urlpatterns = [
    path("admin/", admin.site.urls),
    path(
        "workspace/publications/",
        include("publishing.workspace_urls"),
    ),
    path("", views.public_home, name="home"),
    path("", include("profiles.urls")),
    path("", include("base.urls")),
    path("api/", include("base.api.urls")),
    path("publications/", include("publishing.urls")),
    path("governance/", include("governance.urls")),
    path("organizations/", include("organizations.urls")),
]

urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)


def custom_400_error(request, exception):
    return render(request, "400.html", status=400)


def custom_403_error(request, exception):
    return render(request, "403.html", status=403)


def custom_404_error(request, exception):
    return render(request, "404.html", status=404)


def custom_500_error(request):
    return render(request, "500.html", status=500)


handler400 = custom_400_error
handler403 = custom_403_error
handler404 = custom_404_error
handler500 = custom_500_error
