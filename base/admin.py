
from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import UserCreationForm

from .models import Room, Topic, Message, User


class FreedumAdminUserCreationForm(UserCreationForm):
    email = forms.EmailField(required=True)
    name = forms.CharField(max_length=50, required=False)

    class Meta:
        model = User
        fields = ("username", "email", "name")

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()

        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("This email is already registered.")

        return email


@admin.register(User)
class FreedumUserAdmin(UserAdmin):
    add_form = FreedumAdminUserCreationForm

    list_display = (
        "username",
        "email",
        "name",
        "is_active",
        "is_staff",
        "is_superuser",
        "date_joined",
    )

    list_filter = (
        "is_active",
        "is_staff",
        "is_superuser",
        "date_joined",
    )

    search_fields = (
        "username",
        "email",
        "name",
        "first_name",
        "last_name",
    )

    ordering = ("email",)

    fieldsets = (
        (None, {"fields": ("username", "password")}),
        ("Identity", {
            "fields": (
                "email",
                "name",
                "first_name",
                "last_name",
                "bio",
                "avatar",
            )
        }),
        ("Account permissions", {
            "fields": (
                "is_active",
                "is_staff",
                "is_superuser",
                "groups",
                "user_permissions",
            )
        }),
        ("Important dates", {
            "fields": ("last_login", "date_joined")
        }),
    )

    add_fieldsets = (
        (None, {
            "classes": ("wide",),
            "fields": (
                "username",
                "email",
                "name",
                "password1",
                "password2",
                "is_active",
                "is_staff",
            ),
        }),
    )


@admin.register(Room)
class RoomAdmin(admin.ModelAdmin):
    list_display = ("name", "host", "topic", "created")
    search_fields = ("name", "description", "host__username")
    list_filter = ("topic",)


@admin.register(Topic)
class TopicAdmin(admin.ModelAdmin):
    list_display = ("name",)
    search_fields = ("name",)


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ("user", "room", "created")
    search_fields = ("body", "user__username", "room__name")
    list_filter = ("created",)


admin.site.site_header = "Freedum Administration"
admin.site.site_title = "Freedum Admin"
admin.site.index_title = "Platform Management"
