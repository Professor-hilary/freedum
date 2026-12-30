from django import forms

from .models import Profile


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
