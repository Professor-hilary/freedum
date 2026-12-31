from django.db import IntegrityError, transaction
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from datetime import timedelta

from django.utils import timezone

from publishing.models import Article
from taxonomy.models import Category, EditorialDivision
from .models import Profile


User = get_user_model()


class ProfileModelTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="testuser",
            email="test@example.com",
            password="TestPassword123!",
        )

    def test_profile_belongs_to_one_user(self):
        profile = Profile.objects.create(
            user=self.user,
            display_name="Test Contributor",
        )

        self.assertEqual(profile.user, self.user)
        self.assertEqual(self.user.profile, profile)

    def test_profile_is_private_by_default(self):
        profile = Profile.objects.create(
            user=self.user,
            display_name="Test Contributor",
        )

        self.assertFalse(profile.is_public)

    def test_user_cannot_have_multiple_profiles(self):
        Profile.objects.create(
            user=self.user,
            display_name="First Profile",
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Profile.objects.create(
                    user=self.user,
                    display_name="Second Profile",
                )


class ProfileRegistrationTests(TestCase):

    def test_registration_creates_private_profile(self):
        response = self.client.post(
            reverse("register"),
            {
                "username": "NewContributor",
                "email": "contributor@example.com",
                "password1": "StrongPassword123!",
                "password2": "StrongPassword123!",
            },
        )

        self.assertRedirects(response, reverse("workspace"))

        user = User.objects.get(username="newcontributor")

        self.assertTrue(self.client.session.get("_auth_user_id"))

        profile = Profile.objects.get(user=user)

        self.assertEqual(
            profile.display_name,
            user.name,
        )
        self.assertFalse(profile.is_public)

    def test_registration_creates_exactly_one_profile(self):
        self.client.post(
            reverse("register"),
            {
                "username": "UniqueContributor",
                "email": "unique@example.com",
                "password1": "StrongPassword123!",
                "password2": "StrongPassword123!",
            },
        )

        user = User.objects.get(username="uniquecontributor")

        self.assertEqual(
            Profile.objects.filter(user=user).count(),
            1,
        )


class ProfileSettingsTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="profileowner",
            email="owner@example.com",
            password="TestPassword123!",
            name="Original Name",
        )

        self.profile = Profile.objects.create(
            user=self.user,
            display_name="Original Name",
        )

        self.url = reverse("profiles:settings")

    def test_anonymous_user_cannot_access_settings(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response.url)

    def test_settings_page_renders_both_sections(self):
        self.client.force_login(self.user)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "profiles/settings.html",
        )

        self.assertContains(response, "Contributor profile")
        self.assertContains(response, "Account information")

    def test_user_can_update_contributor_profile(self):
        self.client.force_login(self.user)

        response = self.client.post(
            self.url,
            {
                "save_profile": "1",
                "display_name": "Updated Contributor",
                "headline": "Researcher and Writer",
                "biography": "A contributor biography.",
                "location": "Kampala",
                "website": "https://example.com",
                "is_public": "on",
            },
        )

        self.assertRedirects(response, self.url)

        self.profile.refresh_from_db()
        self.user.refresh_from_db()

        self.assertEqual(
            self.profile.display_name,
            "Updated Contributor",
        )
        self.assertEqual(
            self.profile.headline,
            "Researcher and Writer",
        )
        self.assertEqual(
            self.profile.location,
            "Kampala",
        )
        self.assertTrue(self.profile.is_public)

        self.assertEqual(
            self.user.name,
            "Updated Contributor",
        )
        self.assertEqual(
            self.user.bio,
            "A contributor biography.",
        )

    def test_profile_settings_do_not_change_account_login_identity(self):
        self.client.force_login(self.user)

        original_username = self.user.username
        original_email = self.user.email

        self.client.post(
            self.url,
            {
                "save_profile": "1",
                "display_name": "New Display Name",
                "headline": "",
                "biography": "",
                "location": "",
                "website": "",
            },
        )

        self.user.refresh_from_db()

        self.assertEqual(self.user.username, original_username)
        self.assertEqual(self.user.email, original_email)

    def test_user_can_update_account_information(self):
        self.client.force_login(self.user)

        response = self.client.post(
            self.url,
            {
                "save_account": "1",
                "username": "updatedowner",
                "email": "updated@example.com",
            },
        )

        self.assertRedirects(response, self.url)

        self.user.refresh_from_db()

        self.assertEqual(self.user.username, "updatedowner")
        self.assertEqual(self.user.email, "updated@example.com")

    def test_duplicate_email_is_rejected(self):
        User.objects.create_user(
            username="anotheruser",
            email="another@example.com",
            password="TestPassword123!",
        )

        self.client.force_login(self.user)

        response = self.client.post(
            self.url,
            {
                "save_account": "1",
                "username": self.user.username,
                "email": "another@example.com",
            },
        )

        self.assertEqual(response.status_code, 200)

        self.user.refresh_from_db()

        self.assertEqual(
            self.user.email,
            "owner@example.com",
        )

    def test_missing_legacy_profile_is_created(self):
        self.profile.delete()
        self.client.force_login(self.user)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)

        profile = Profile.objects.get(user=self.user)

        self.assertEqual(
            profile.display_name,
            self.user.name or self.user.get_username(),
        )
        self.assertFalse(profile.is_public)

    def test_old_profile_route_redirects_to_settings(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("profiles:edit"))

        self.assertRedirects(response, self.url)

    def test_old_account_route_redirects_to_settings(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("update-user"))

        self.assertRedirects(response, self.url)


class PublicContributorViewTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="publicwriter",
            email="writer@example.com",
            password="TestPassword123!",
        )

        self.profile = Profile.objects.create(
            user=self.user,
            display_name="Public Writer",
            headline="Independent Researcher",
            biography="A public contributor biography.",
            location="Uganda",
            is_public=True,
        )

        self.url = reverse(
            "profiles:public_detail",
            kwargs={"username": self.user.username},
        )

    def test_public_profile_is_accessible(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Public Writer")
        self.assertContains(response, "Independent Researcher")
        self.assertContains(response, "A public contributor biography.")

    def test_private_profile_returns_404(self):
        self.profile.is_public = False
        self.profile.save()

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 404)

    def test_unknown_contributor_returns_404(self):
        response = self.client.get(
            reverse(
                "profiles:public_detail",
                kwargs={"username": "unknown-contributor"},
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_public_profile_does_not_expose_account_email(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, self.user.email)

    def test_public_profile_does_not_expose_private_account_bio(self):
        self.user.bio = "This is private legacy account information."
        self.user.save()

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(
            response,
            "This is private legacy account information.",
        )


class PublicContributorPublicationHistoryTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            username="historywriter",
            email="history@example.com",
            password="TestPassword123!",
        )

        cls.profile = Profile.objects.create(
            user=cls.user,
            display_name="History Writer",
            is_public=True,
        )

        cls.division = EditorialDivision.objects.get(
            slug="engineering-technology",
        )

        cls.category = Category.objects.create(
            division=cls.division,
            name="Contributor History",
            slug="contributor-history",
        )

    def create_article(
        self,
        *,
        title,
        slug,
        status=Article.Status.PUBLISHED,
        published_at=None,
    ):
        if status == Article.Status.PUBLISHED and published_at is None:
            published_at = timezone.now() - timedelta(days=1)

        return Article.objects.create(
            author=self.profile,
            division=self.division,
            category=self.category,
            title=title,
            slug=slug,
            summary="Contributor history test article.",
            body="Test article content.",
            status=status,
            published_at=published_at,
            published_by=(self.user if status == Article.Status.PUBLISHED else None),
        )

    def test_public_profile_lists_published_articles(self):
        article = self.create_article(
            title="Published Contribution",
            slug="published-contribution",
        )

        response = self.client.get(
            reverse(
                "profiles:public_detail",
                kwargs={"username": self.user.username},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, article.title)

    def test_public_profile_does_not_list_draft_articles(self):
        self.create_article(
            title="Private Draft Contribution",
            slug="private-draft-contribution",
            status=Article.Status.DRAFT,
        )

        response = self.client.get(
            reverse(
                "profiles:public_detail",
                kwargs={"username": self.user.username},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Private Draft Contribution")

    def test_public_profile_does_not_list_future_publications(self):
        self.create_article(
            title="Future Contribution",
            slug="future-contribution",
            published_at=timezone.now() + timedelta(days=2),
        )

        response = self.client.get(
            reverse(
                "profiles:public_detail",
                kwargs={"username": self.user.username},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Future Contribution")

    def test_publication_history_is_ordered_newest_first(self):
        older = self.create_article(
            title="Older Contribution",
            slug="older-contribution",
            published_at=timezone.now() - timedelta(days=10),
        )

        newer = self.create_article(
            title="Newer Contribution",
            slug="newer-contribution",
            published_at=timezone.now() - timedelta(days=2),
        )

        response = self.client.get(
            reverse(
                "profiles:public_detail",
                kwargs={"username": self.user.username},
            )
        )

        self.assertEqual(response.status_code, 200)

        articles = list(response.context["articles"])

        self.assertEqual(
            [article.pk for article in articles],
            [newer.pk, older.pk],
        )

    def test_published_article_link_uses_public_article_route(self):
        article = self.create_article(
            title="Linked Public Contribution",
            slug="linked-public-contribution",
        )

        response = self.client.get(
            reverse(
                "profiles:public_detail",
                kwargs={"username": self.user.username},
            )
        )

        self.assertEqual(response.status_code, 200)

        article_url = reverse(
            "publishing:article-detail",
            kwargs={"slug": article.slug},
        )

        self.assertContains(response, f'href="{article_url}"')
        self.assertNotContains(
            response,
            f'href="/publications/{article.slug}/"',
        )

    def test_public_contributor_profile_uses_public_design_system(self):
        response = self.client.get(
            reverse(
                "profiles:public_detail",
                kwargs={"username": self.user.username},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "profiles/detail.html")
        self.assertContains(response, 'class="public-shell"')
        self.assertContains(response, "Published contributions")
