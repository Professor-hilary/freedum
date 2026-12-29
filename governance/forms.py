from django import forms
from django.contrib.auth import get_user_model

from .models import GovernanceAssignment


User = get_user_model()


class GovernanceAppointmentForm(forms.Form):
    user = forms.ModelChoiceField(
        queryset=User.objects.none(),
        label="Appointee",
    )
    role = forms.ChoiceField(
        choices=GovernanceAssignment.Role.choices,
        label="Institutional role",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["user"].queryset = (
            User.objects.filter(is_active=True)
            .order_by("username")
        )

    def clean_user(self):
        user = self.cleaned_data["user"]

        if not user.is_active:
            raise forms.ValidationError(
                "Only active accounts can receive appointments."
            )

        return user


class GovernanceRevocationForm(forms.Form):
    reason = forms.CharField(
        label="Reason for revocation",
        widget=forms.Textarea(attrs={"rows": 3}),
        min_length=10,
        max_length=2000,
    )
