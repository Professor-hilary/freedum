from django.contrib.auth import get_user_model
from django.test import TestCase

from organizations.models import Membership, Organization
from profiles.models import Profile
from taxonomy.models import Category, EditorialDivision

from .models import Article
from .queries import contributor_articles
from .services import create_article


User = get_user_model()


class ContributorArticleQueryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.editor_user = User.objects.create_user(
            username="query_editor",
            email="query_editor@example.com",
            password="test-password",
        )
        cls.author_user = User.objects.create_user(
            username="query_author",
            email="query_author@example.com",
            password="test-password",
        )
        cls.outsider_user = User.objects.create_user(
            username="query_outsider",
            email="query_outsider@example.com",
            password="test-password",
        )

        cls.editor = Profile.objects.create(
            user=cls.editor_user,
            display_name="Organization Editor",
        )
        cls.author = Profile.objects.create(
            user=cls.author_user,
            display_name="Article Author",
        )
        cls.outsider = Profile.objects.create(
            user=cls.outsider_user,
            display_name="Unrelated User",
        )

        cls.division = EditorialDivision.objects.get(
            slug="engineering-technology",
        )
        cls.category = Category.objects.create(
            division=cls.division,
            name="Query Testing",
            slug="query-testing",
        )

        cls.organization = Organization.objects.create(
            name="Query Test Organization",
            slug="query-test-organization",
            organization_type=Organization.OrganizationType.RESEARCH_INSTITUTION,
            created_by=cls.editor_user,
        )

        cls.editor_membership = Membership.objects.create(
            organization=cls.organization,
            user=cls.editor_user,
            role=Membership.Role.EDITOR,
            status=Membership.Status.ACTIVE,
        )
        cls.author_membership = Membership.objects.create(
            organization=cls.organization,
            user=cls.author_user,
            role=Membership.Role.MEMBER,
            status=Membership.Status.ACTIVE,
        )

        cls.individual_article, _ = create_article(
            actor=cls.author_user,
            author=cls.author,
            division=cls.division,
            category=cls.category,
            title="Individual Draft",
            slug="query-individual-draft",
        )

        cls.organization_article, _ = create_article(
            actor=cls.editor_user,
            author=cls.author,
            organization=cls.organization,
            division=cls.division,
            category=cls.category,
            title="Organization Draft",
            slug="query-organization-draft",
        )

    def article_ids_for(self, actor):
        return set(contributor_articles(actor=actor).values_list("id", flat=True))

    def test_individual_author_sees_own_individual_article(self):
        self.assertEqual(
            self.article_ids_for(self.author_user),
            {self.individual_article.id, self.organization_article.id},
        )

    def test_organization_editor_sees_organization_articles(self):
        self.assertEqual(
            self.article_ids_for(self.editor_user),
            {self.organization_article.id},
        )

    def test_unrelated_user_sees_no_articles(self):
        self.assertEqual(
            self.article_ids_for(self.outsider_user),
            set(),
        )

    def test_suspended_author_cannot_access_attributed_organization_article(self):
        self.author_membership.status = Membership.Status.SUSPENDED
        self.author_membership.save(update_fields=["status"])

        self.assertEqual(
            self.article_ids_for(self.author_user),
            {self.individual_article.id},
        )

    def test_suspended_editor_cannot_access_organization_articles(self):
        self.editor_membership.status = Membership.Status.SUSPENDED
        self.editor_membership.save(update_fields=["status"])

        self.assertEqual(
            self.article_ids_for(self.editor_user),
            set(),
        )

    def test_anonymous_actor_sees_no_articles(self):
        self.assertFalse(
            contributor_articles(actor=None).exists(),
        )
