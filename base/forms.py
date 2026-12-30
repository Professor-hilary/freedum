from django.forms import ModelForm
from django.contrib.auth.forms import (
    UserCreationForm,
    PasswordResetForm,
    SetPasswordForm,
)
from django import forms
from .models import Room, User


class RoomForm(ModelForm):
    class Meta:
        model = Room
        fields = "__all__"
        exclude = ["host", "participants"]


# class UserForm(ModelForm):
#     class Meta:
#         model = User
#         fields = ["avatar", "name", "username", "email", "bio"]


class LoginForm(forms.Form):
    email = forms.EmailField(
        max_length=50,
        widget=forms.EmailInput(
            attrs={
                "autocomplete": "email",
                "placeholder": "you@example.com",
                "class": "auth-input",
            }
        ),
    )
    password = forms.CharField(
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "autocomplete": "current-password",
                "placeholder": "Your password",
                "class": "auth-input",
            }
        ),
    )


class NewUserCreationForm(UserCreationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["username"].widget.attrs.update(
            {
                "class": "auth-input",
                "autocomplete": "username",
                "placeholder": "Choose a username",
            }
        )
        self.fields["password1"].widget.attrs.update(
            {
                "class": "auth-input",
                "autocomplete": "new-password",
                "placeholder": "Create a password",
            }
        )
        self.fields["password2"].widget.attrs.update(
            {
                "class": "auth-input",
                "autocomplete": "new-password",
                "placeholder": "Enter your password again",
            }
        )

    email = forms.EmailField(
        max_length=50,
        required=True,
        widget=forms.EmailInput(
            attrs={
                "autocomplete": "email",
                "placeholder": "you@example.com",
                "class": "auth-input",
            }
        ),
    )
    display_name = forms.CharField(
        max_length=50,
        required=False,
        widget=forms.TextInput(
            attrs={
                "autocomplete": "name",
                "placeholder": "How your name should appear",
                "class": "auth-input",
            }
        ),
    )

    class Meta:
        model = User
        fields = ["username", "email", "display_name", "password1", "password2"]

    def clean_username(self):
        username = self.cleaned_data["username"].strip().lower()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("This username is already taken.")
        return username

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("This email is already registered.")
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.username = self.cleaned_data["username"]
        user.email = self.cleaned_data["email"]
        display_name = self.cleaned_data.get("display_name", "").strip()
        user.name = display_name or user.username[:50]

        if commit:
            user.save()
            self.save_m2m()

        return user


class FreedumPasswordResetForm(PasswordResetForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["email"].widget.attrs.update(
            {
                "class": "auth-input",
                "autocomplete": "email",
                "placeholder": "you@example.com",
            }
        )

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()


class FreedumSetPasswordForm(SetPasswordForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        for field_name in ("new_password1", "new_password2"):
            self.fields[field_name].widget.attrs.update(
                {
                    "class": "auth-input",
                    "autocomplete": "new-password",
                }
            )
