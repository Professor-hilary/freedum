from django import forms
from django.utils.text import slugify

from .models import Organization


class OrganizationCreateForm(forms.ModelForm):
    slug = forms.SlugField(required=False)

    class Meta:
        model = Organization
        fields = [
            "name",
            "slug",
            "organization_type",
            "description",
            "website",
            "location",
        ]
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "organization_type": forms.Select(attrs={"class": "form-control"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 5}),
            "website": forms.URLInput(
                attrs={"class": "form-control", "placeholder": "https://"}
            ),
            "location": forms.TextInput(attrs={"class": "form-control"}),
        }

    def clean_slug(self):
        slug = self.cleaned_data.get("slug") or slugify(
            self.cleaned_data.get("name", "")
        )

        if not slug:
            raise forms.ValidationError("Enter a valid organization name.")

        if Organization.objects.filter(slug=slug).exists():
            raise forms.ValidationError(
                "An organization with this URL identifier already exists."
            )

        return slug


class OrganizationProfileForm(forms.ModelForm):
    class Meta:
        model = Organization
        fields = [
            "name",
            "organization_type",
            "description",
            "website",
            "location",
            "is_public",
        ]
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "organization_type": forms.Select(attrs={"class": "form-control"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 5}),
            "website": forms.URLInput(
                attrs={"class": "form-control", "placeholder": "https://"}
            ),
            "location": forms.TextInput(attrs={"class": "form-control"}),
            "is_public": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }
        help_texts = {
            "is_public": (
                "When enabled, the organization appears in the public directory "
                "with its published articles. Membership details remain private."
            ),
        }


class MemberInviteForm(forms.Form):
    email = forms.EmailField(
        widget=forms.EmailInput(
            attrs={
                "class": "form-control",
                "placeholder": "member@example.com",
            }
        )
    )


class MembershipRoleForm(forms.Form):
    role = forms.ChoiceField(
        choices=[
            (OrganizationRole, label)
            for OrganizationRole, label in [
                ("administrator", "Administrator"),
                ("editor", "Editor"),
                ("member", "Member"),
            ]
        ],
        widget=forms.Select(attrs={"class": "form-control"}),
    )
