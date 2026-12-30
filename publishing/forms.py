from django import forms

from organizations.models import Membership, Organization
from taxonomy.models import Category, EditorialDivision, Tag
from profiles.models import Profile
from governance.models import GovernanceAssignment
from governance.services import has_active_governance_role

from .models import ArticleReview, EditorialAssignment

ORGANIZATION_EDITOR_ROLES = (
    Membership.Role.OWNER,
    Membership.Role.ADMINISTRATOR,
    Membership.Role.EDITOR,
)


class ArticleCreateForm(forms.Form):
    title = forms.CharField(
        max_length=240,
        widget=forms.TextInput(
            attrs={
                "class": "writer-input writer-title-input",
                "placeholder": "Give your article a clear, descriptive title",
                "autocomplete": "off",
                "maxlength": "240",
            }
        ),
    )

    division = forms.ModelChoiceField(
        queryset=EditorialDivision.objects.none(),
        empty_label="Choose an editorial division",
        widget=forms.Select(attrs={"class": "writer-input writer-select"}),
    )

    category = forms.ModelChoiceField(
        queryset=Category.objects.none(),
        empty_label="Choose a category",
        widget=forms.Select(attrs={"class": "writer-input writer-select"}),
    )

    organization = forms.ModelChoiceField(
        queryset=Organization.objects.none(),
        required=False,
        empty_label="Personal contribution",
        widget=forms.Select(attrs={"class": "writer-input writer-select"}),
    )

    summary = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={
                "class": "writer-input writer-summary-input",
                "rows": 3,
                "placeholder": "Briefly explain what this article is about.",
            }
        ),
    )

    body = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={
                "class": "writer-source",
                "rows": 20,
                "placeholder": "Begin writing your article...",
                "data-editor-source": "",
                "aria-hidden": "true",
                "tabindex": "-1",
            }
        ),
    )

    tags = forms.ModelMultipleChoiceField(
        queryset=Tag.objects.none(),
        required=False,
        widget=forms.SelectMultiple(
            attrs={
                "class": "writer-input writer-tags-input",
                "size": "6",
            }
        ),
    )

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["division"].queryset = EditorialDivision.objects.filter(
            is_active=True,
        )

        self.fields["category"].queryset = Category.objects.filter(
            is_active=True,
            division__is_active=True,
        ).select_related("division")

        self.fields["tags"].queryset = Tag.objects.filter(
            is_active=True,
        )

        eligible_organization_ids = Membership.objects.filter(
            user=user,
            status=Membership.Status.ACTIVE,
            role__in=ORGANIZATION_EDITOR_ROLES,
        ).values_list("organization_id", flat=True)

        self.fields["organization"].queryset = Organization.objects.filter(
            pk__in=eligible_organization_ids,
        )

    def clean(self):
        cleaned_data = super().clean()

        division = cleaned_data.get("division")
        category = cleaned_data.get("category")

        if division and category and category.division_id != division.pk:
            self.add_error(
                "category",
                "Choose a category belonging to the selected division.",
            )

        return cleaned_data


class ReviewerAssignmentForm(forms.Form):
    reviewer = forms.ModelChoiceField(
        queryset=Profile.objects.none(),
        empty_label="Choose an eligible reviewer",
        widget=forms.Select(attrs={"class": "writer-input writer-select"}),
    )

    def __init__(self, *args, division, article_author, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["reviewer"].queryset = (
            Profile.objects.filter(
                editorial_assignments__division=division,
                editorial_assignments__role=EditorialAssignment.Role.REVIEWER,
                editorial_assignments__revoked_at__isnull=True,
                user__is_active=True,
            )
            .exclude(pk=article_author.pk)
            .select_related("user")
            .distinct()
            .order_by("display_name")
        )


class ArticleReviewForm(forms.Form):
    decision = forms.ChoiceField(
        choices=ArticleReview.Decision.choices,
        widget=forms.Select(attrs={"class": "writer-input writer-select"}),
    )

    feedback = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={
                "class": "writer-input",
                "rows": 6,
                "placeholder": "Explain your assessment and any requested changes.",
            }
        ),
    )

    def clean(self):
        cleaned_data = super().clean()
        decision = cleaned_data.get("decision")
        feedback = cleaned_data.get("feedback", "").strip()

        if (
            decision
            in {
                ArticleReview.Decision.REVISION_REQUESTED,
                ArticleReview.Decision.REJECTED,
            }
            and not feedback
        ):
            self.add_error(
                "feedback",
                "Feedback is required for this decision.",
            )

        return cleaned_data


class ArticleReturnForRevisionForm(forms.Form):
    note = forms.CharField(
        label="Reason for returning the article",
        min_length=5,
        max_length=2000,
        widget=forms.Textarea(
            attrs={
                "class": "writer-input",
                "rows": 5,
                "placeholder": (
                    "Explain why the article is being returned "
                    "and what the author should address."
                ),
            }
        ),
    )


class EditorialAssignmentForm(forms.Form):
    division = forms.ModelChoiceField(
        queryset=EditorialDivision.objects.none(),
        widget=forms.Select(attrs={"class": "writer-input writer-select"}),
    )

    profile = forms.ModelChoiceField(
        queryset=Profile.objects.none(),
        label="Contributor",
        widget=forms.Select(attrs={"class": "writer-input writer-select"}),
    )

    role = forms.ChoiceField(
        choices=(),
        widget=forms.Select(attrs={"class": "writer-input writer-select"}),
    )

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)

        self.actor = actor

        self.is_governance_administrator = has_active_governance_role(
            actor,
            GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR,
        )

        if self.is_governance_administrator:
            self.fields["division"].queryset = (
                EditorialDivision.objects.filter(is_active=True)
            )

            self.fields["role"].choices = [
                (
                    EditorialAssignment.Role.DIVISION_EDITOR,
                    EditorialAssignment.Role.DIVISION_EDITOR.label,
                )
            ]

        else:
            editor_divisions = EditorialAssignment.objects.filter(
                profile__user=actor,
                role=EditorialAssignment.Role.DIVISION_EDITOR,
                revoked_at__isnull=True,
                division__is_active=True,
            ).values_list("division_id", flat=True)

            self.fields["division"].queryset = EditorialDivision.objects.filter(
                pk__in=editor_divisions,
                is_active=True,
            )

            self.fields["role"].choices = [
                (
                    EditorialAssignment.Role.REVIEWER,
                    EditorialAssignment.Role.REVIEWER.label,
                )
            ]

        self.fields["profile"].queryset = (
            Profile.objects.filter(user__is_active=True)
            .exclude(user=actor)
            .select_related("user")
            .order_by("display_name")
        )
