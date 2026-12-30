from django import forms

from django.contrib.auth import get_user_model

from .models import Profile


User = get_user_model()


class ProfileForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = [
            "display_name",
            "headline",
            "biography",
            "location",
            "website",
            "is_public",
        ]
        widgets = {
            "display_name": forms.TextInput(
                attrs={"class": "form-control", "maxlength": 120}
            ),
            "headline": forms.TextInput(
                attrs={"class": "form-control", "maxlength": 180}
            ),
            "biography": forms.Textarea(
                attrs={"class": "form-control", "rows": 6}
            ),
            "location": forms.TextInput(
                attrs={"class": "form-control", "maxlength": 120}
            ),
            "website": forms.URLInput(
                attrs={"class": "form-control", "placeholder": "https://"}
            ),
            "is_public": forms.CheckboxInput(
                attrs={"class": "form-check-input"}
            ),
        }
        labels = {
            "display_name": "Public display name",
            "headline": "Professional headline",
            "biography": "Biography",
            "location": "Location",
            "website": "Website",
            "is_public": "Make my contributor profile public",
        }
        help_texts = {
            "is_public": (
                "When enabled, visitors can view your contributor profile "
                "and published articles attributed to you."
            ),
        }


class AccountSettingsForm(forms.ModelForm):
    class Meta:
        model = User
        fields = [
            "avatar",
            "username",
            "email",
        ]
        widgets = {
            "avatar": forms.ClearableFileInput(
                attrs={"class": "settings-input"}
            ),
            "username": forms.TextInput(
                attrs={
                    "class": "settings-input",
                    "autocomplete": "username",
                }
            ),
            "email": forms.EmailInput(
                attrs={
                    "class": "settings-input",
                    "autocomplete": "email",
                }
            ),
        }

    def clean_username(self):
        username = self.cleaned_data["username"].strip()

        if (
            User.objects.filter(username__iexact=username)
            .exclude(pk=self.instance.pk)
            .exists()
        ):
            raise forms.ValidationError(
                "This username is already taken."
            )

        return username

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()

        if (
            User.objects.filter(email__iexact=email)
            .exclude(pk=self.instance.pk)
            .exists()
        ):
            raise forms.ValidationError(
                "This email is already registered."
            )

        return email
