from django.contrib import admin

from .models import Profile


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = (
        "display_name",
        "user",
        "is_public",
        "created_at",
    )
    list_filter = ("is_public",)
    search_fields = (
        "display_name",
        "user__username",
        "user__email",
    )
    readonly_fields = ("created_at", "updated_at")
