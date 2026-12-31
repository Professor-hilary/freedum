from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from datetime import timedelta

from profiles.models import Profile
from taxonomy.models import Category, EditorialDivision

from .models import Article
from .services import create_article


User = get_user_model()


class PublicArticleViewTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.author_user = User.objects.create_user(
            username="public_author",
            email="public-author@example.com",
            password="test-password",
        )

        cls.publisher_user = User.objects.create_superuser(
            username="public_publisher",
            email="public-publisher@example.com",
            password="test-password",
        )

        cls.author_profile = Profile.objects.create(
            user=cls.author_user,
            display_name="Public Author",
            is_public=False,
        )

        cls.division = EditorialDivision.objects.create(
            name="Public Engineering",
            slug="public-engineering",
        )

        cls.category = Category.objects.create(
            division=cls.division,
            name="Software",
            slug="software",
        )

        cls.published_article = cls.create_article(
            "Published Article",
            "published-article",
        )

        cls.draft_article = cls.create_article(
            "Draft Article",
            "draft-article",
        )

        cls.archived_article = cls.create_article(
            "Archived Article",
            "archived-article",
        )

        cls.published_article.status = Article.Status.PUBLISHED
        cls.published_article.published_at = timezone.now()
        cls.published_article.published_by = cls.publisher_user
        cls.published_article.save(
            update_fields=[
                "status",
                "published_at",
                "published_by",
            ]
        )

        cls.archived_article.status = Article.Status.ARCHIVED
        cls.archived_article.save(update_fields=["status"])

        cls.future_article = cls.create_article(
            "Future Article",
            "future-article",
        )

        cls.future_article.status = Article.Status.PUBLISHED
        cls.future_article.published_at = timezone.now() + timedelta(days=7)
        cls.future_article.published_by = cls.publisher_user
        cls.future_article.save(
            update_fields=[
                "status",
                "published_at",
                "published_by",
            ]
        )

    @classmethod
    def create_article(cls, title, slug):
        article, _revision = create_article(
            actor=cls.author_user,
            author=cls.author_profile,
            division=cls.division,
            category=cls.category,
            title=title,
            slug=slug,
            summary=f"Summary for {title}",
            body=f"# {title}\n\nArticle content.",
        )

        return article

    def test_listing_shows_only_published_articles(self):
        response = self.client.get(reverse("publishing:article-list"))

        self.assertEqual(response.status_code, 200)

        articles = list(response.context["articles"])

        self.assertIn(self.published_article, articles)
        self.assertNotIn(self.draft_article, articles)
        self.assertNotIn(self.archived_article, articles)

    def test_published_article_is_accessible(self):
        response = self.client.get(
            reverse(
                "publishing:article-detail",
                kwargs={"slug": self.published_article.slug},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context["article"],
            self.published_article,
        )

    def test_draft_article_returns_404(self):
        response = self.client.get(
            reverse(
                "publishing:article-detail",
                kwargs={"slug": self.draft_article.slug},
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_archived_article_returns_404(self):
        response = self.client.get(
            reverse(
                "publishing:article-detail",
                kwargs={"slug": self.archived_article.slug},
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_private_author_profile_does_not_hide_published_article(self):
        response = self.client.get(
            reverse(
                "publishing:article-detail",
                kwargs={"slug": self.published_article.slug},
            )
        )

        self.assertEqual(response.status_code, 200)

    def test_search_finds_published_article(self):
        response = self.client.get(
            reverse("publishing:article-list"),
            {"q": "Published Article"},
        )

        self.assertEqual(response.status_code, 200)

        articles = list(response.context["articles"])

        self.assertIn(self.published_article, articles)
        self.assertNotIn(self.draft_article, articles)

    def test_division_filter_returns_matching_articles(self):
        response = self.client.get(
            reverse(
                "publishing:division",
                kwargs={"division_slug": self.division.slug},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            self.published_article,
            list(response.context["articles"]),
        )

    def test_category_filter_returns_matching_articles(self):
        response = self.client.get(
            reverse(
                "publishing:category",
                kwargs={
                    "division_slug": self.division.slug,
                    "category_slug": self.category.slug,
                },
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            self.published_article,
            list(response.context["articles"]),
        )

    def test_listing_hides_future_dated_publications(self):
        response = self.client.get(reverse("publishing:article-list"))

        self.assertEqual(response.status_code, 200)

        articles = list(response.context["articles"])

        self.assertNotIn(self.future_article, articles)

    def test_future_dated_publication_returns_404(self):
        response = self.client.get(
            reverse(
                "publishing:article-detail",
                kwargs={"slug": self.future_article.slug},
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_article_summary_is_passed_to_shared_markdown_renderer(self):
        summary = "A **formatted** summary with `inline code`."
        self.published_article.summary = summary
        self.published_article.save(update_fields=["summary"])

        response = self.client.get(
            reverse(
                "publishing:article-detail",
                kwargs={"slug": self.published_article.slug},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="article-lead freedum-markdown"')
        self.assertContains(response, 'data-markdown-content')
        self.assertContains(response, summary)
