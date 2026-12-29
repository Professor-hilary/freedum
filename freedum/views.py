
from django.shortcuts import render

from taxonomy.models import EditorialDivision


def public_home(request):
    divisions = EditorialDivision.objects.filter(
        is_active=True
    ).order_by("display_order", "name")

    return render(
        request,
        "public/home.html",
        {"divisions": divisions},
    )
