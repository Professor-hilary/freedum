from django.db import IntegrityError, transaction
from django.test import TestCase
from django.db.models.deletion import ProtectedError

from .models import Category, EditorialDivision, Tag


class EditorialDivisionTests(TestCase):

    def test_initial_editorial_divisions_exist(self):
        expected_slugs = {
            "ideas-perspectives",
            "research-knowledge",
            "engineering-technology",
            "enterprise-industry",
            "arts-culture",
            "society-development",
        }

        actual_slugs = set(
            EditorialDivision.objects.values_list("slug", flat=True)
        )

        self.assertTrue(expected_slugs.issubset(actual_slugs))

    def test_division_slug_is_unique(self):
        EditorialDivision.objects.create(
            name="Technology",
            slug="technology",
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                EditorialDivision.objects.create(
                    name="Another Technology",
                    slug="technology",
                )


class CategoryTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.division = EditorialDivision.objects.create(
            name="Engineering & Technology",
            slug="engineering-technology-test",
        )

        cls.other_division = EditorialDivision.objects.create(
            name="Research & Knowledge",
            slug="research-knowledge-test",
        )

    def test_category_belongs_to_division(self):
        category = Category.objects.create(
            division=self.division,
            name="Software Engineering",
            slug="software-engineering",
        )

        self.assertEqual(category.division, self.division)
        self.assertIn(category, self.division.categories.all())

    def test_category_slug_is_unique_within_division(self):
        Category.objects.create(
            division=self.division,
            name="Software Engineering",
            slug="software-engineering",
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Category.objects.create(
                    division=self.division,
                    name="Another Software Engineering",
                    slug="software-engineering",
                )

    def test_same_category_slug_allowed_in_different_divisions(self):
        Category.objects.create(
            division=self.division,
            name="Innovation",
            slug="innovation",
        )

        category = Category.objects.create(
            division=self.other_division,
            name="Innovation",
            slug="innovation",
        )

        self.assertEqual(category.slug, "innovation")

    def test_division_with_categories_cannot_be_deleted(self):
        Category.objects.create(
            division=self.division,
            name="Software Engineering",
            slug="software-engineering",
        )

        with self.assertRaises(ProtectedError):
            self.division.delete()


class TagTests(TestCase):

    def test_tag_slug_is_globally_unique(self):
        Tag.objects.create(
            name="Python",
            slug="python",
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Tag.objects.create(
                    name="Python Programming",
                    slug="python",
                )

    def test_tag_is_active_by_default(self):
        tag = Tag.objects.create(
            name="Engineering",
            slug="engineering",
        )

        self.assertTrue(tag.is_active)
