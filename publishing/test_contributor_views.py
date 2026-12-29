from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from organizations.models import Membership, Organization
from profiles.models import Profile
from taxonomy.models import Category, EditorialDivision

from .models import Article
from .queries import contributor_articles
from .services import create_article


User = get_user_model()


class ContributorDashboardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author_user = User.objects.create_user(
            username="dashboard_author",
            email="dashboard_author@example.com",
            password="test-password",
        )
        cls.other_user = User.objects.create_user(
            username="dashboard_other",
            email="dashboard_other@example.com",
            password="test-password",
        )

        cls.author = Profile.objects.create(
            user=cls.author_user,
            display_name="Dashboard Author",
        )
        cls.other = Profile.objects.create(
            user=cls.other_user,
            display_name="Other Contributor",
        )

        cls.division = EditorialDivision.objects.get(
            slug="engineering-technology",
        )
        cls.category = Category.objects.create(
            division=cls.division,
            name="Dashboard Testing",
            slug="dashboard-testing",
        )

        cls.organization = Organization.objects.create(
            name="Dashboard Organization",
            slug="dashboard-organization",
            organization_type=Organization.OrganizationType.RESEARCH_INSTITUTION,
            created_by=cls.author_user,
        )

        Membership.objects.create(
            organization=cls.organization,
            user=cls.author_user,
            role=Membership.Role.OWNER,
            status=Membership.Status.ACTIVE,
        )
        Membership.objects.create(
            organization=cls.organization,
            user=cls.other_user,
            role=Membership.Role.MEMBER,
            status=Membership.Status.ACTIVE,
        )

        cls.own_article, _ = create_article(
            actor=cls.author_user,
            author=cls.author,
            division=cls.division,
            category=cls.category,
            title="My Private Draft",
            slug="dashboard-my-private-draft",
        )

        cls.other_article, _ = create_article(
            actor=cls.author_user,
            author=cls.other,
            organization=cls.organization,
            division=cls.division,
            category=cls.category,
            title="Organization Contributor Draft",
            slug="dashboard-other-draft",
        )

    def test_anonymous_user_is_redirected_to_login(self):
        response = self.client.get(
            reverse("publishing_workspace:dashboard"),
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response.url)

    def test_authenticated_user_can_open_dashboard(self):
        self.client.force_login(self.author_user)

        response = self.client.get(
            reverse("publishing_workspace:dashboard"),
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "publishing/workspace/dashboard.html",
        )

    def test_dashboard_displays_only_authorized_articles(self):
        self.client.force_login(self.author_user)

        response = self.client.get(
            reverse("publishing_workspace:dashboard"),
        )

        self.assertContains(response, "My Private Draft")

        visible_articles = contributor_articles(actor=self.author_user)

        self.assertContains(response, "Organization Contributor Draft")

    def test_dashboard_does_not_expose_unrelated_articles(self):
        self.client.force_login(self.author_user)

        response = self.client.get(
            reverse("publishing_workspace:dashboard"),
        )

        self.assertNotContains(response, "An unrelated private article")

    def test_dashboard_displays_status_counts(self):
        self.client.force_login(self.author_user)

        response = self.client.get(
            reverse("publishing_workspace:dashboard"),
        )

        visible_articles = contributor_articles(actor=self.author_user)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["total_articles"], 2)

        counts = {
            item["value"]: item["count"] for item in response.context["status_summary"]
        }

        self.assertEqual(counts[Article.Status.DRAFT], 2)

        def test_anonymous_user_cannot_open_article_creation(self):
            response = self.client.get(
                reverse("publishing_workspace:create"),
            )

            self.assertEqual(response.status_code, 302)
            self.assertIn("/login/", response.url)

        def test_authenticated_user_can_open_article_creation(self):
            self.client.force_login(self.author_user)

            response = self.client.get(
                reverse("publishing_workspace:create"),
            )

            self.assertEqual(response.status_code, 200)
            self.assertTemplateUsed(
                response,
                "publishing/workspace/editor.html",
            )

        def test_contributor_can_create_article_and_initial_revision(self):
            self.client.force_login(self.author_user)

            response = self.client.post(
                reverse("publishing_workspace:create"),
                {
                    "title": "A New Engineering Article",
                    "division": self.division.pk,
                    "category": self.category.pk,
                    "organization": "",
                    "summary": "A test article summary.",
                    "body": "# Introduction\n\nThis is the article body.",
                    "change_summary": "Initial article draft.",
                    "tags": [],
                },
            )

            self.assertRedirects(
                response,
                reverse("publishing_workspace:dashboard"),
            )

            article = Article.objects.get(
                title="A New Engineering Article",
            )

            self.assertEqual(article.author, self.author)
            self.assertEqual(article.status, Article.Status.DRAFT)
            self.assertEqual(
                article.body, "# Introduction\n\nThis is the article body."
            )

            self.assertEqual(article.revisions.count(), 1)

            revision = article.revisions.get()

            self.assertEqual(revision.revision_number, 1)
            self.assertEqual(revision.created_by, self.author)
            self.assertEqual(revision.body, article.body)

        def test_creation_rejects_category_from_another_division(self):
            self.client.force_login(self.author_user)

            other_division = EditorialDivision.objects.create(
                name="Other Test Division",
                slug="other-test-division",
                is_active=True,
            )

            other_category = Category.objects.create(
                division=other_division,
                name="Other Test Category",
                slug="other-test-category",
            )

            response = self.client.post(
                reverse("publishing_workspace:create"),
                {
                    "title": "Invalid Classification Article",
                    "division": self.division.pk,
                    "category": other_category.pk,
                    "organization": "",
                    "summary": "",
                    "body": "",
                    "change_summary": "",
                    "tags": [],
                },
            )

            self.assertEqual(response.status_code, 200)
            self.assertFalse(
                Article.objects.filter(
                    title="Invalid Classification Article",
                ).exists()
            )

            self.assertIn("category", response.context["form"].errors)
