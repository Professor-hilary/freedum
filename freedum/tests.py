from django.test import TestCase
from django.urls import reverse
from taxonomy.models import EditorialDivision
from django.contrib.auth import get_user_model


class PublicHomepageTests(TestCase):

    def test_root_displays_public_homepage(self):
        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "public/home.html")

    def test_public_homepage_does_not_use_legacy_layout(self):
        response = self.client.get(reverse("home"))

        self.assertTemplateUsed(response, "public/base.html")
        self.assertNotContains(response, "Notebooks")

    def test_homepage_displays_active_editorial_divisions(self):
        active_division = EditorialDivision.objects.create(
            name="Homepage Test Division",
            slug="homepage-test-division",
            description="A test editorial division.",
            display_order=999,
            is_active=True,
        )

        inactive_division = EditorialDivision.objects.create(
            name="Inactive Test Division",
            slug="inactive-test-division",
            is_active=False,
        )

        response = self.client.get(reverse("home"))

        self.assertContains(response, active_division.name)
        self.assertContains(response, active_division.description)
        self.assertContains(
            response,
            reverse(
                "publishing:division",
                kwargs={"division_slug": active_division.slug},
            ),
        )
        self.assertNotContains(response, inactive_division.name)


class WorkspaceRouteTests(TestCase):

    def test_workspace_displays_legacy_notebook_feed(self):
        User = get_user_model()

        user = User.objects.create_user(
            username="workspace_test_user",
            email="workspace-test@example.com",
            password="StrongPassword123!",
        )

        self.client.force_login(user)

        response = self.client.get(reverse("workspace"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "base/home.html")
        self.assertContains(response, "My Freedum")
        self.assertContains(response, "Your notebooks")
