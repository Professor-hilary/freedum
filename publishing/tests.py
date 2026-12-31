from datetime import timedelta
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.urls import reverse
from django.test import TestCase
from django.db import IntegrityError, transaction

from organizations.services import create_organization
from organizations.models import Membership, Organization
from profiles.models import Profile
from governance.models import GovernanceAssignment
from taxonomy.models import Category, EditorialDivision, Tag

from .models import (
    Article,
    ArticleRevision,
    ArticleReview,
    ArticleReviewAssignment,
    ArticleWorkflowEvent,
    EditorialAssignment,
)

from .services import (
    assign_article_reviewer,
    assign_editorial_assignment,
    create_article,
    publish_article,
    revoke_editorial_assignment,
    return_rejected_article_for_revision,
    save_article,
    submit_article_for_review,
    submit_article_review,
)


User = get_user_model()


class ArticleServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.editor_user = User.objects.create_user(
            username="editor",
            email="editor@example.com",
            password="test-password",
        )
        cls.author_user = User.objects.create_user(
            username="author",
            email="author@example.com",
            password="test-password",
        )
        cls.outsider_user = User.objects.create_user(
            username="outsider",
            email="outsider@example.com",
            password="test-password",
        )

        cls.editor = Profile.objects.create(
            user=cls.editor_user,
            display_name="Editorial Editor",
        )
        cls.author = Profile.objects.create(
            user=cls.author_user,
            display_name="Article Author",
        )
        cls.outsider = Profile.objects.create(
            user=cls.outsider_user,
            display_name="Outside Contributor",
        )

        cls.division = EditorialDivision.objects.get(slug="engineering-technology")
        cls.category = Category.objects.create(
            division=cls.division,
            name="Software Engineering",
            slug="software-engineering",
        )
        cls.tag = Tag.objects.create(
            name="Python",
            slug="python",
        )
        cls.second_tag = Tag.objects.create(
            name="Django",
            slug="django",
        )

        cls.organization = Organization.objects.create(
            name="Freedum Research",
            slug="freedum-research",
            organization_type=Organization.OrganizationType.RESEARCH_INSTITUTION,
            created_by=cls.editor_user,
        )
        Membership.objects.create(
            organization=cls.organization,
            user=cls.outsider_user,
            role=Membership.Role.MEMBER,
            status=Membership.Status.ACTIVE,
        )
        Membership.objects.create(
            organization=cls.organization,
            user=cls.editor_user,
            role=Membership.Role.OWNER,
            status=Membership.Status.ACTIVE,
        )
        Membership.objects.create(
            organization=cls.organization,
            user=cls.author_user,
            role=Membership.Role.MEMBER,
            status=Membership.Status.ACTIVE,
        )

    def create_individual_article(self):
        return create_article(
            actor=self.author_user,
            author=self.author,
            division=self.division,
            category=self.category,
            title="An Introduction to Python",
            slug="introduction-to-python",
            body="# Python\n\nAn introductory article.",
            tags=[self.tag],
        )

    def create_organization_article(self):
        return create_article(
            actor=self.editor_user,
            author=self.author,
            organization=self.organization,
            division=self.division,
            category=self.category,
            title="Engineering Research",
            slug="engineering-research",
            body="# Research\n\nAn organizational article.",
            tags=[self.tag],
        )

    def test_individual_author_can_create_article(self):
        article, revision = self.create_individual_article()

        self.assertEqual(article.author, self.author)
        self.assertIsNone(article.organization)
        self.assertEqual(article.status, Article.Status.DRAFT)
        self.assertEqual(revision.revision_number, 1)
        self.assertEqual(revision.created_by, self.author)
        self.assertEqual(list(revision.tags.all()), [self.tag])

    def test_organization_editor_can_attribute_another_member(self):
        article, revision = self.create_organization_article()

        self.assertEqual(article.author, self.author)
        self.assertEqual(article.organization, self.organization)
        self.assertEqual(revision.created_by, self.editor)

    def test_non_editor_cannot_create_organizational_article(self):
        with self.assertRaises(ValidationError):
            create_article(
                actor=self.author_user,
                author=self.author,
                organization=self.organization,
                division=self.division,
                category=self.category,
                title="Unauthorized Article",
                slug="unauthorized-article",
            )

    def test_organization_editor_cannot_attribute_inactive_member(self):
        membership = Membership.objects.get(
            organization=self.organization,
            user=self.author_user,
        )
        membership.status = Membership.Status.SUSPENDED
        membership.save(update_fields=["status", "updated_at"])

        with self.assertRaises(ValidationError):
            self.create_organization_article()

    def test_individual_author_can_save_article_and_create_revision(self):
        article, initial_revision = self.create_individual_article()

        article, revision = save_article(
            article=article,
            actor=self.author_user,
            title="An Introduction to Python u2014 Revised",
            slug="introduction-to-python",
            division=self.division,
            category=self.category,
            body="# Python\n\nThe revised article.",
            tags=[self.tag],
            change_summary="Improved the introduction.",
        )

        self.assertEqual(article.status, Article.Status.DRAFT)
        self.assertEqual(revision.revision_number, 2)
        self.assertEqual(revision.created_by, self.author)
        self.assertEqual(article.revisions.count(), 2)
        self.assertEqual(initial_revision.title, "An Introduction to Python")

    def test_organization_editor_can_edit_attributed_article(self):
        article, _ = self.create_organization_article()

        article, revision = save_article(
            article=article,
            actor=self.editor_user,
            title="Engineering Research u2014 Revised",
            slug="engineering-research",
            division=self.division,
            category=self.category,
            body="Updated organizational research.",
            tags=[self.tag],
            change_summary="Editorial improvements.",
        )

        self.assertEqual(article.author, self.author)
        self.assertEqual(revision.created_by, self.editor)

    def test_unchanged_save_does_not_create_revision(self):
        article, _ = self.create_individual_article()

        article, revision = save_article(
            article=article,
            actor=self.author_user,
            title=article.title,
            slug=article.slug,
            division=self.division,
            category=article.category,
            summary=article.summary,
            body=article.body,
            tags=[self.tag],
        )

        self.assertIsNone(revision)
        self.assertEqual(article.revisions.count(), 1)

    def test_unrelated_user_cannot_edit_individual_article(self):
        article, _ = self.create_individual_article()

        with self.assertRaises(ValidationError):
            save_article(
                article=article,
                actor=self.outsider_user,
                title="Unauthorized Change",
                slug=article.slug,
                division=self.division,
                category=self.category,
                body="Unauthorized content.",
            )

    def test_omitted_tags_are_preserved_when_saving_article(self):
        article, _ = self.create_individual_article()

        article, revision = save_article(
            article=article,
            actor=self.author_user,
            title="An Introduction to Python u2014 Revised",
            slug=article.slug,
            division=self.division,
            category=self.category,
            summary=article.summary,
            body="Updated article content.",
            tags=None,
        )

        self.assertIsNotNone(revision)
        self.assertEqual(
            list(article.tags.all()),
            [self.tag],
        )
        self.assertEqual(
            list(revision.tags.all()),
            [self.tag],
        )

    def test_revision_preserves_original_tag_snapshot(self):
        article, initial_revision = self.create_individual_article()

        article, new_revision = save_article(
            article=article,
            actor=self.author_user,
            title=article.title,
            slug=article.slug,
            division=self.division,
            category=self.category,
            summary=article.summary,
            body="Updated article content.",
            tags=[self.second_tag],
            change_summary="Updated article classification.",
        )

        self.assertEqual(
            list(initial_revision.tags.all()),
            [self.tag],
        )

        self.assertEqual(
            list(new_revision.tags.all()),
            [self.second_tag],
        )

        self.assertEqual(
            list(article.tags.all()),
            [self.second_tag],
        )

    def test_invalid_revision_does_not_save_article_changes(self):
        article, _ = self.create_individual_article()

        original_body = article.body

        with self.assertRaises(ValidationError):
            save_article(
                article=article,
                actor=self.author_user,
                title=article.title,
                slug=article.slug,
                division=self.division,
                category=self.category,
                summary=article.summary,
                body="This change must be rolled back.",
                tags=[self.tag],
                change_summary="x" * 301,
            )

        article.refresh_from_db()

        self.assertEqual(article.body, original_body)
        self.assertEqual(article.revisions.count(), 1)

    def test_suspended_author_loses_edit_access_but_editor_retains_it(self):
        article, _ = self.create_organization_article()

        membership = Membership.objects.get(
            organization=self.organization,
            user=self.author_user,
        )
        membership.status = Membership.Status.SUSPENDED
        membership.save(update_fields=["status", "updated_at"])

        # The attributed author can no longer edit.
        with self.assertRaises(ValidationError):
            save_article(
                article=article,
                actor=self.author_user,
                title="Unauthorized Revision",
                slug=article.slug,
                division=self.division,
                category=self.category,
                body="The suspended author cannot make this change.",
            )

        # The organization editor retains editing authority.
        article, revision = save_article(
            article=article,
            actor=self.editor_user,
            title="Editorially Revised Research",
            slug=article.slug,
            division=self.division,
            category=self.category,
            body="The authorized editor can still make this change.",
        )

        self.assertEqual(article.author, self.author)
        self.assertEqual(revision.created_by, self.editor)

    def test_ordinary_organization_member_cannot_edit_another_members_article(self):
        article, _ = self.create_organization_article()

        with self.assertRaises(ValidationError):
            save_article(
                article=article,
                actor=self.outsider_user,
                title="Unauthorized Organizational Edit",
                slug=article.slug,
                division=self.division,
                category=self.category,
                body="An ordinary member must not edit this article.",
            )

    def test_article_rejects_category_from_another_division(self):

        another_division = EditorialDivision.objects.get(slug="arts-culture")

        another_category = Category.objects.create(
            division=another_division,
            name="Literature",
            slug="literature",
        )

        with self.assertRaises(ValidationError):
            create_article(
                actor=self.author_user,
                author=self.author,
                division=self.division,
                category=another_category,
                title="Misclassified Article",
                slug="misclassified-article",
            )

    def test_inactive_tag_cannot_be_added_to_article(self):
        inactive_tag = Tag.objects.create(
            name="Inactive Tag",
            slug="inactive-tag",
            is_active=False,
        )

        with self.assertRaises(ValidationError):
            create_article(
                actor=self.author_user,
                author=self.author,
                title="Article with inactive tag",
                slug="article-with-inactive-tag",
                division=self.division,
                category=self.category,
                tags=[inactive_tag],
            )

        self.assertFalse(
            Article.objects.filter(slug="article-with-inactive-tag").exists()
        )

    def test_inactive_tag_cannot_be_added_when_saving_article(self):
        article, _ = create_article(
            actor=self.author_user,
            author=self.author,
            title="Existing Article",
            slug="existing-article-inactive-tag",
            division=self.division,
            category=self.category,
        )

        inactive_tag = Tag.objects.create(
            name="Inactive Editing Tag",
            slug="inactive-editing-tag",
            is_active=False,
        )

        with self.assertRaises(ValidationError):
            save_article(
                actor=self.author_user,
                article=article,
                title=article.title,
                slug=article.slug,
                division=article.division,
                category=article.category,
                tags=[inactive_tag],
            )

        article.refresh_from_db()

        self.assertFalse(article.tags.filter(pk=inactive_tag.pk).exists())
        self.assertEqual(article.revisions.count(), 1)

    def test_individual_author_can_submit_draft_for_review(self):
        article, _ = self.create_individual_article()

        article = submit_article_for_review(
            article=article,
            actor=self.author_user,
        )

        self.assertEqual(article.status, Article.Status.IN_REVIEW)
        self.assertEqual(article.current_review_round, 1)

    def test_organization_editor_can_submit_article_for_review(self):
        article, _ = self.create_organization_article()

        article = submit_article_for_review(
            article=article,
            actor=self.editor_user,
        )

        self.assertEqual(article.status, Article.Status.IN_REVIEW)
        self.assertEqual(article.current_review_round, 1)

    def test_unrelated_user_cannot_submit_article_for_review(self):
        article, _ = self.create_individual_article()

        with self.assertRaises(ValidationError):
            submit_article_for_review(
                article=article,
                actor=self.outsider_user,
            )

        article.refresh_from_db()
        self.assertEqual(article.status, Article.Status.DRAFT)
        self.assertEqual(article.current_review_round, 0)

    def test_article_cannot_be_submitted_twice_in_same_review_cycle(self):
        article, _ = self.create_individual_article()

        submit_article_for_review(
            article=article,
            actor=self.author_user,
        )

        with self.assertRaises(ValidationError):
            submit_article_for_review(
                article=article,
                actor=self.author_user,
            )

        article.refresh_from_db()
        self.assertEqual(article.current_review_round, 1)

    def test_revision_requested_article_can_be_resubmitted(self):
        article, _ = self.create_individual_article()

        article.status = Article.Status.REVISION_REQUESTED
        article.current_review_round = 1
        article.save(update_fields=["status", "current_review_round", "updated_at"])

        article = submit_article_for_review(
            article=article,
            actor=self.author_user,
        )

        self.assertEqual(article.status, Article.Status.IN_REVIEW)
        self.assertEqual(article.current_review_round, 2)

    def test_submission_does_not_automatically_assign_reviewer(self):
        article, _ = self.create_individual_article()

        article = submit_article_for_review(
            article=article,
            actor=self.author_user,
        )

        self.assertFalse(article.review_assignments.exists())


class EditorialAssignmentServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin_user = User.objects.create_superuser(
            username="freedum_admin",
            email="admin@example.com",
            password="test-password",
        )

        GovernanceAssignment.objects.create(
            user=cls.admin_user,
            role=GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR,
            assigned_by=cls.admin_user,
        )

        cls.staff_user = User.objects.create_user(
            username="staff",
            email="staff@example.com",
            password="test-password",
            is_staff=True,
        )

        cls.editor_user = User.objects.create_user(
            username="division_editor",
            email="division-editor@example.com",
            password="test-password",
        )

        cls.reviewer_user = User.objects.create_user(
            username="reviewer",
            email="reviewer@example.com",
            password="test-password",
        )

        cls.second_reviewer_user = User.objects.create_user(
            username="second_reviewer",
            email="second-reviewer@example.com",
            password="test-password",
        )

        cls.admin_profile = Profile.objects.create(
            user=cls.admin_user,
            display_name="Freedum Administrator",
        )

        cls.editor_profile = Profile.objects.create(
            user=cls.editor_user,
            display_name="Engineering Division Editor",
        )

        cls.reviewer_profile = Profile.objects.create(
            user=cls.reviewer_user,
            display_name="Engineering Reviewer",
        )

        cls.second_reviewer_profile = Profile.objects.create(
            user=cls.second_reviewer_user,
            display_name="Second Reviewer",
        )

        cls.division = EditorialDivision.objects.create(
            name="Engineering",
            slug="assignment-engineering",
        )

        cls.other_division = EditorialDivision.objects.create(
            name="Research",
            slug="assignment-research",
        )

        # Establish the division editor's authority through
        # an appointment made by a Freedum administrator.
        cls.editorial_assignment = EditorialAssignment.objects.create(
            profile=cls.editor_profile,
            division=cls.division,
            role=EditorialAssignment.Role.DIVISION_EDITOR,
            assigned_by=cls.admin_user,
        )

    def test_governance_administrator_can_appoint_division_editor(self):
        assignment = assign_editorial_assignment(
            actor=self.admin_user,
            profile=self.reviewer_profile,
            division=self.other_division,
            role=EditorialAssignment.Role.DIVISION_EDITOR,
        )

        self.assertEqual(
            assignment.role,
            EditorialAssignment.Role.DIVISION_EDITOR,
        )
        self.assertEqual(assignment.division, self.other_division)
        self.assertEqual(assignment.assigned_by, self.admin_user)

    def test_governance_administrator_cannot_appoint_reviewer(self):
        with self.assertRaises(ValidationError):
            assign_editorial_assignment(
                actor=self.admin_user,
                profile=self.reviewer_profile,
                division=self.division,
                role=EditorialAssignment.Role.REVIEWER,
            )

        self.assertFalse(
            EditorialAssignment.objects.filter(
                profile=self.reviewer_profile,
                division=self.division,
                role=EditorialAssignment.Role.REVIEWER,
                revoked_at__isnull=True,
            ).exists()
        )

    def test_division_editor_can_appoint_reviewer_in_own_division(self):
        assignment = assign_editorial_assignment(
            actor=self.editor_user,
            profile=self.reviewer_profile,
            division=self.division,
            role=EditorialAssignment.Role.REVIEWER,
        )

        self.assertEqual(
            assignment.role,
            EditorialAssignment.Role.REVIEWER,
        )
        self.assertEqual(assignment.division, self.division)
        self.assertEqual(assignment.assigned_by, self.editor_user)

    def test_division_editor_cannot_appoint_reviewer_in_another_division(self):
        with self.assertRaises(ValidationError):
            assign_editorial_assignment(
                actor=self.editor_user,
                profile=self.reviewer_profile,
                division=self.other_division,
                role=EditorialAssignment.Role.REVIEWER,
            )

    def test_division_editor_cannot_appoint_another_division_editor(self):
        with self.assertRaises(ValidationError):
            assign_editorial_assignment(
                actor=self.editor_user,
                profile=self.reviewer_profile,
                division=self.division,
                role=EditorialAssignment.Role.DIVISION_EDITOR,
            )

    def test_staff_without_editorial_authority_cannot_appoint_reviewer(self):
        self.assertTrue(self.staff_user.is_staff)
        self.assertFalse(self.staff_user.is_superuser)

        with self.assertRaises(ValidationError):
            assign_editorial_assignment(
                actor=self.staff_user,
                profile=self.reviewer_profile,
                division=self.division,
                role=EditorialAssignment.Role.REVIEWER,
            )

    def test_division_editor_cannot_appoint_themselves(self):
        with self.assertRaises(ValidationError):
            assign_editorial_assignment(
                actor=self.editor_user,
                profile=self.editor_profile,
                division=self.division,
                role=EditorialAssignment.Role.REVIEWER,
            )

    def test_inactive_account_cannot_receive_editorial_assignment(self):
        self.reviewer_user.is_active = False
        self.reviewer_user.save(update_fields=["is_active"])

        with self.assertRaises(ValidationError):
            assign_editorial_assignment(
                actor=self.editor_user,
                profile=self.reviewer_profile,
                division=self.division,
                role=EditorialAssignment.Role.REVIEWER,
            )

    def test_duplicate_active_assignment_is_rejected(self):
        assign_editorial_assignment(
            actor=self.editor_user,
            profile=self.reviewer_profile,
            division=self.division,
            role=EditorialAssignment.Role.REVIEWER,
        )

        with self.assertRaises(ValidationError):
            assign_editorial_assignment(
                actor=self.editor_user,
                profile=self.reviewer_profile,
                division=self.division,
                role=EditorialAssignment.Role.REVIEWER,
            )

        self.assertEqual(
            EditorialAssignment.objects.filter(
                profile=self.reviewer_profile,
                division=self.division,
                role=EditorialAssignment.Role.REVIEWER,
                revoked_at__isnull=True,
            ).count(),
            1,
        )

    def test_governance_administrator_cannot_revoke_reviewer_assignment(self):
        assignment = assign_editorial_assignment(
            actor=self.editor_user,
            profile=self.reviewer_profile,
            division=self.division,
            role=EditorialAssignment.Role.REVIEWER,
        )

        with self.assertRaises(ValidationError):
            revoke_editorial_assignment(
                actor=self.admin_user,
                assignment=assignment,
            )

        assignment.refresh_from_db()
        self.assertTrue(assignment.is_active)

    def test_division_editor_can_revoke_reviewer_in_own_division(self):
        assignment = assign_editorial_assignment(
            actor=self.editor_user,
            profile=self.reviewer_profile,
            division=self.division,
            role=EditorialAssignment.Role.REVIEWER,
        )

        revoked = revoke_editorial_assignment(
            actor=self.editor_user,
            assignment=assignment,
        )

        self.assertFalse(revoked.is_active)
        self.assertEqual(revoked.revoked_by, self.editor_user)

    def test_division_editor_cannot_revoke_reviewer_in_another_division(self):
        assignment = EditorialAssignment.objects.create(
            profile=self.reviewer_profile,
            division=self.other_division,
            role=EditorialAssignment.Role.REVIEWER,
            assigned_by=self.admin_user,
        )

        with self.assertRaises(ValidationError):
            revoke_editorial_assignment(
                actor=self.editor_user,
                assignment=assignment,
            )

        assignment.refresh_from_db()
        self.assertTrue(assignment.is_active)

    def test_division_editor_cannot_revoke_another_division_editor(self):
        assignment = EditorialAssignment.objects.create(
            profile=self.reviewer_profile,
            division=self.division,
            role=EditorialAssignment.Role.DIVISION_EDITOR,
            assigned_by=self.admin_user,
        )

        with self.assertRaises(ValidationError):
            revoke_editorial_assignment(
                actor=self.editor_user,
                assignment=assignment,
            )

        assignment.refresh_from_db()
        self.assertTrue(assignment.is_active)

    def test_staff_without_editorial_authority_cannot_revoke_assignment(self):
        assignment = assign_editorial_assignment(
            actor=self.editor_user,
            profile=self.reviewer_profile,
            division=self.division,
            role=EditorialAssignment.Role.REVIEWER,
        )

        with self.assertRaises(ValidationError):
            revoke_editorial_assignment(
                actor=self.staff_user,
                assignment=assignment,
            )

        assignment.refresh_from_db()
        self.assertTrue(assignment.is_active)

    def test_revoked_assignment_can_be_reappointed_without_losing_history(self):
        original = assign_editorial_assignment(
            actor=self.editor_user,
            profile=self.reviewer_profile,
            division=self.division,
            role=EditorialAssignment.Role.REVIEWER,
        )

        revoke_editorial_assignment(
            actor=self.editor_user,
            assignment=original,
        )

        replacement = assign_editorial_assignment(
            actor=self.editor_user,
            profile=self.reviewer_profile,
            division=self.division,
            role=EditorialAssignment.Role.REVIEWER,
        )

        original.refresh_from_db()

        self.assertNotEqual(original.pk, replacement.pk)
        self.assertFalse(original.is_active)
        self.assertTrue(replacement.is_active)

        self.assertEqual(
            EditorialAssignment.objects.filter(
                profile=self.reviewer_profile,
                division=self.division,
                role=EditorialAssignment.Role.REVIEWER,
            ).count(),
            2,
        )

    def test_already_revoked_assignment_cannot_be_revoked_again(self):
        assignment = assign_editorial_assignment(
            actor=self.editor_user,
            profile=self.reviewer_profile,
            division=self.division,
            role=EditorialAssignment.Role.REVIEWER,
        )

        revoke_editorial_assignment(
            actor=self.editor_user,
            assignment=assignment,
        )

        with self.assertRaises(ValidationError):
            revoke_editorial_assignment(
                actor=self.editor_user,
                assignment=assignment,
            )

    def test_superuser_without_governance_appointment_cannot_appoint_editor(self):
        unappointed_admin = User.objects.create_superuser(
            username="unappointed_admin",
            email="unappointed-admin@example.com",
            password="test-password",
        )

        with self.assertRaises(ValidationError):
            assign_editorial_assignment(
                actor=unappointed_admin,
                profile=self.reviewer_profile,
                division=self.division,
                role=EditorialAssignment.Role.DIVISION_EDITOR,
            )


class ArticleReviewAssignmentModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author_user = User.objects.create_user(
            username="review_author",
            email="review-author@example.com",
            password="test-password",
        )
        cls.reviewer_user = User.objects.create_user(
            username="review_reviewer",
            email="review-reviewer@example.com",
            password="test-password",
        )
        cls.editor_user = User.objects.create_user(
            username="review_editor",
            email="review-editor@example.com",
            password="test-password",
        )

        cls.author = Profile.objects.create(
            user=cls.author_user,
            display_name="Review Author",
        )
        cls.reviewer = Profile.objects.create(
            user=cls.reviewer_user,
            display_name="Review Reviewer",
        )

        division = EditorialDivision.objects.create(
            name="Review Engineering",
            slug="review-engineering",
        )
        category = Category.objects.create(
            division=division,
            name="Review Software",
            slug="review-software",
        )

        cls.article, _ = create_article(
            actor=cls.author_user,
            author=cls.author,
            division=division,
            category=category,
            title="Review Workflow",
            slug="review-workflow",
        )

    def test_new_article_starts_at_review_round_zero(self):
        self.assertEqual(self.article.current_review_round, 0)

    def test_article_can_have_one_reviewer_per_round(self):
        assignment = ArticleReviewAssignment.objects.create(
            article=self.article,
            review_round=1,
            reviewer=self.reviewer,
            assigned_by=self.editor_user,
        )

        self.assertEqual(assignment.review_round, 1)
        self.assertEqual(assignment.reviewer, self.reviewer)
        self.assertEqual(assignment.assigned_by, self.editor_user)

    def test_article_cannot_have_two_reviewers_in_same_round(self):
        ArticleReviewAssignment.objects.create(
            article=self.article,
            review_round=1,
            reviewer=self.reviewer,
            assigned_by=self.editor_user,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ArticleReviewAssignment.objects.create(
                    article=self.article,
                    review_round=1,
                    reviewer=self.author,
                    assigned_by=self.editor_user,
                )

    def test_article_cannot_have_two_decisions_in_same_round(self):
        ArticleReview.objects.create(
            article=self.article,
            review_round=1,
            reviewer=self.reviewer,
            decision=ArticleReview.Decision.APPROVED,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ArticleReview.objects.create(
                    article=self.article,
                    review_round=1,
                    reviewer=self.author,
                    decision=ArticleReview.Decision.REJECTED,
                )


class ArticleReviewerAssignmentServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            username="review_admin",
            email="review_admin@example.com",
            password="test-password",
        )
        cls.editor_user = User.objects.create_user(
            username="division_editor",
            email="division_editor@example.com",
            password="test-password",
        )
        cls.author_user = User.objects.create_user(
            username="review_author",
            email="review_author@example.com",
            password="test-password",
        )
        cls.reviewer_user = User.objects.create_user(
            username="appointed_reviewer",
            email="appointed_reviewer@example.com",
            password="test-password",
        )
        cls.other_reviewer_user = User.objects.create_user(
            username="other_reviewer",
            email="other_reviewer@example.com",
            password="test-password",
        )
        cls.unappointed_user = User.objects.create_user(
            username="unappointed",
            email="unappointed@example.com",
            password="test-password",
        )
        cls.staff_user = User.objects.create_user(
            username="ordinary_staff",
            email="ordinary_staff@example.com",
            password="test-password",
            is_staff=True,
        )

        cls.editor_profile = Profile.objects.create(
            user=cls.editor_user,
            display_name="Division Editor",
        )
        cls.author_profile = Profile.objects.create(
            user=cls.author_user,
            display_name="Article Author",
        )
        cls.reviewer_profile = Profile.objects.create(
            user=cls.reviewer_user,
            display_name="Appointed Reviewer",
        )
        cls.other_reviewer_profile = Profile.objects.create(
            user=cls.other_reviewer_user,
            display_name="Other Reviewer",
        )
        cls.unappointed_profile = Profile.objects.create(
            user=cls.unappointed_user,
            display_name="Unappointed Contributor",
        )

        cls.division = EditorialDivision.objects.create(
            name="Reviewer Assignment Engineering",
            slug="reviewer-assignment-engineering",
        )
        cls.other_division = EditorialDivision.objects.create(
            name="Reviewer Assignment Research",
            slug="reviewer-assignment-research",
        )

        cls.category = Category.objects.create(
            division=cls.division,
            name="Engineering Articles",
            slug="reviewer-engineering-articles",
        )
        cls.other_category = Category.objects.create(
            division=cls.other_division,
            name="Research Articles",
            slug="reviewer-research-articles",
        )

        EditorialAssignment.objects.create(
            profile=cls.editor_profile,
            division=cls.division,
            role=EditorialAssignment.Role.DIVISION_EDITOR,
            assigned_by=cls.admin,
        )

        EditorialAssignment.objects.create(
            profile=cls.reviewer_profile,
            division=cls.division,
            role=EditorialAssignment.Role.REVIEWER,
            assigned_by=cls.admin,
        )

        EditorialAssignment.objects.create(
            profile=cls.other_reviewer_profile,
            division=cls.other_division,
            role=EditorialAssignment.Role.REVIEWER,
            assigned_by=cls.admin,
        )

    def create_article(
        self,
        *,
        status=Article.Status.IN_REVIEW,
        review_round=1,
        division=None,
        category=None,
    ):
        division = division or self.division
        category = category or (
            self.category if division == self.division else self.other_category
        )

        return Article.objects.create(
            author=self.author_profile,
            division=division,
            category=category,
            title="Reviewer Assignment Test Article",
            slug=f"reviewer-assignment-{Article.objects.count()}",
            body="Test article body.",
            status=status,
            current_review_round=review_round,
        )

    def test_superuser_without_division_editor_appointment_cannot_assign_reviewer(self):
        article = self.create_article()

        with self.assertRaises(ValidationError):
            assign_article_reviewer(
                article=article,
                reviewer=self.reviewer_profile,
                actor=self.admin,
            )

        self.assertFalse(
            ArticleReviewAssignment.objects.filter(article=article).exists()
        )

    def test_division_editor_can_assign_reviewer_in_own_division(self):
        article = self.create_article()

        assignment = assign_article_reviewer(
            article=article,
            reviewer=self.reviewer_profile,
            actor=self.editor_user,
        )

        self.assertEqual(assignment.reviewer, self.reviewer_profile)

    def test_division_editor_cannot_assign_reviewer_in_another_division(self):
        article = self.create_article(division=self.other_division)

        with self.assertRaises(ValidationError):
            assign_article_reviewer(
                article=article,
                reviewer=self.other_reviewer_profile,
                actor=self.editor_user,
            )

    def test_ordinary_staff_cannot_assign_reviewer(self):
        article = self.create_article()

        with self.assertRaises(ValidationError):
            assign_article_reviewer(
                article=article,
                reviewer=self.reviewer_profile,
                actor=self.staff_user,
            )

    def test_unappointed_contributor_cannot_be_assigned(self):
        article = self.create_article()

        with self.assertRaises(ValidationError):
            assign_article_reviewer(
                article=article,
                reviewer=self.unappointed_profile,
                actor=self.admin,
            )

    def test_revoked_reviewer_cannot_be_assigned(self):
        appointment = EditorialAssignment.objects.get(
            profile=self.reviewer_profile,
            division=self.division,
            role=EditorialAssignment.Role.REVIEWER,
            revoked_at__isnull=True,
        )
        appointment.revoked_at = timezone.now()
        appointment.revoked_by = self.admin
        appointment.save(update_fields=["revoked_at", "revoked_by"])

        article = self.create_article()

        with self.assertRaises(ValidationError):
            assign_article_reviewer(
                article=article,
                reviewer=self.reviewer_profile,
                actor=self.admin,
            )

    def test_inactive_reviewer_cannot_be_assigned(self):
        self.reviewer_user.is_active = False
        self.reviewer_user.save(update_fields=["is_active"])

        article = self.create_article()

        with self.assertRaises(ValidationError):
            assign_article_reviewer(
                article=article,
                reviewer=self.reviewer_profile,
                actor=self.admin,
            )

    def test_author_cannot_review_own_article(self):
        article = self.create_article()

        with self.assertRaises(ValidationError):
            assign_article_reviewer(
                article=article,
                reviewer=self.author_profile,
                actor=self.admin,
            )

    def test_reviewer_cannot_be_assigned_to_draft(self):
        article = self.create_article(status=Article.Status.DRAFT)

        with self.assertRaises(ValidationError):
            assign_article_reviewer(
                article=article,
                reviewer=self.reviewer_profile,
                actor=self.admin,
            )

    def test_duplicate_assignment_in_same_round_is_rejected(self):
        article = self.create_article()

        assign_article_reviewer(
            article=article,
            reviewer=self.reviewer_profile,
            actor=self.editor_user,
        )

        with self.assertRaises(ValidationError):
            assign_article_reviewer(
                article=article,
                reviewer=self.reviewer_profile,
                actor=self.admin,
            )

    def test_assignment_uses_current_review_round(self):
        article = self.create_article(review_round=3)

        assignment = assign_article_reviewer(
            article=article,
            reviewer=self.reviewer_profile,
            actor=self.editor_user,
        )

        self.assertEqual(assignment.review_round, 3)


class ArticleReviewDecisionServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            username="decision_admin",
            email="decision_admin@example.com",
            password="test-password",
        )
        cls.author_user = User.objects.create_user(
            username="decision_author",
            email="decision_author@example.com",
            password="test-password",
        )
        cls.reviewer_user = User.objects.create_user(
            username="decision_reviewer",
            email="decision_reviewer@example.com",
            password="test-password",
        )
        cls.other_reviewer_user = User.objects.create_user(
            username="decision_other",
            email="decision_other@example.com",
            password="test-password",
        )
        cls.unassigned_user = User.objects.create_user(
            username="decision_unassigned",
            email="decision_unassigned@example.com",
            password="test-password",
        )

        cls.author_profile = Profile.objects.create(
            user=cls.author_user,
            display_name="Decision Author",
        )
        cls.reviewer_profile = Profile.objects.create(
            user=cls.reviewer_user,
            display_name="Decision Reviewer",
        )
        cls.other_reviewer_profile = Profile.objects.create(
            user=cls.other_reviewer_user,
            display_name="Other Decision Reviewer",
        )
        cls.unassigned_profile = Profile.objects.create(
            user=cls.unassigned_user,
            display_name="Unassigned Contributor",
        )

        cls.division = EditorialDivision.objects.create(
            name="Decision Test Engineering",
            slug="decision-test-engineering",
        )
        cls.category = Category.objects.create(
            division=cls.division,
            name="Decision Test Articles",
            slug="decision-test-articles",
        )

        EditorialAssignment.objects.create(
            profile=cls.reviewer_profile,
            division=cls.division,
            role=EditorialAssignment.Role.REVIEWER,
            assigned_by=cls.admin,
        )

    def create_article(self, *, review_round=1):
        return Article.objects.create(
            author=self.author_profile,
            division=self.division,
            category=self.category,
            title="Review Decision Test Article",
            slug=f"review-decision-{Article.objects.count()}",
            body="Test article body.",
            status=Article.Status.IN_REVIEW,
            current_review_round=review_round,
        )

    def assign_reviewer(self, article, reviewer=None):
        return ArticleReviewAssignment.objects.create(
            article=article,
            review_round=article.current_review_round,
            reviewer=reviewer or self.reviewer_profile,
            assigned_by=self.admin,
        )

    def test_assigned_reviewer_can_approve_article(self):
        article = self.create_article()
        self.assign_reviewer(article)

        review = submit_article_review(
            article=article,
            decision=ArticleReview.Decision.APPROVED,
            actor=self.reviewer_user,
        )

        article.refresh_from_db()

        self.assertEqual(review.reviewer, self.reviewer_profile)
        self.assertEqual(review.review_round, 1)
        self.assertEqual(article.status, Article.Status.APPROVED)
        self.assertIsNone(article.published_at)
        self.assertIsNone(article.published_by)

    def test_revision_request_changes_article_status(self):
        article = self.create_article()
        self.assign_reviewer(article)

        review = submit_article_review(
            article=article,
            decision=ArticleReview.Decision.REVISION_REQUESTED,
            feedback="Please strengthen the methodology.",
            actor=self.reviewer_user,
        )

        article.refresh_from_db()

        self.assertEqual(
            review.decision,
            ArticleReview.Decision.REVISION_REQUESTED,
        )
        self.assertEqual(
            article.status,
            Article.Status.REVISION_REQUESTED,
        )

    def test_rejection_changes_article_status(self):
        article = self.create_article()
        self.assign_reviewer(article)

        review = submit_article_review(
            article=article,
            decision=ArticleReview.Decision.REJECTED,
            feedback="The submission does not meet editorial requirements.",
            actor=self.reviewer_user,
        )

        article.refresh_from_db()

        self.assertEqual(review.decision, ArticleReview.Decision.REJECTED)
        self.assertEqual(article.status, Article.Status.REJECTED)

    def test_revision_request_requires_feedback(self):
        article = self.create_article()
        self.assign_reviewer(article)

        with self.assertRaises(ValidationError):
            submit_article_review(
                article=article,
                decision=ArticleReview.Decision.REVISION_REQUESTED,
                actor=self.reviewer_user,
            )

        article.refresh_from_db()
        self.assertEqual(article.status, Article.Status.IN_REVIEW)
        self.assertFalse(article.reviews.exists())

    def test_rejection_requires_feedback(self):
        article = self.create_article()
        self.assign_reviewer(article)

        with self.assertRaises(ValidationError):
            submit_article_review(
                article=article,
                decision=ArticleReview.Decision.REJECTED,
                actor=self.reviewer_user,
            )

        article.refresh_from_db()
        self.assertEqual(article.status, Article.Status.IN_REVIEW)
        self.assertFalse(article.reviews.exists())

    def test_approved_decision_does_not_require_feedback(self):
        article = self.create_article()
        self.assign_reviewer(article)

        review = submit_article_review(
            article=article,
            decision=ArticleReview.Decision.APPROVED,
            actor=self.reviewer_user,
        )

        self.assertEqual(review.feedback, "")

    def test_unassigned_contributor_cannot_submit_decision(self):
        article = self.create_article()
        self.assign_reviewer(article)

        with self.assertRaises(ValidationError):
            submit_article_review(
                article=article,
                decision=ArticleReview.Decision.APPROVED,
                actor=self.unassigned_user,
            )

        article.refresh_from_db()
        self.assertEqual(article.status, Article.Status.IN_REVIEW)

    def test_author_cannot_review_own_article(self):
        article = self.create_article()

        ArticleReviewAssignment.objects.create(
            article=article,
            review_round=1,
            reviewer=self.author_profile,
            assigned_by=self.admin,
        )

        with self.assertRaises(ValidationError):
            submit_article_review(
                article=article,
                decision=ArticleReview.Decision.APPROVED,
                actor=self.author_user,
            )

    def test_reviewer_cannot_submit_decision_for_another_round(self):
        article = self.create_article(review_round=2)

        self.assign_reviewer(article)

        with self.assertRaises(ValidationError):
            submit_article_review(
                article=article,
                decision=ArticleReview.Decision.APPROVED,
                actor=self.other_reviewer_user,
            )

    def test_reviewer_cannot_submit_twice_in_same_round(self):
        article = self.create_article()
        self.assign_reviewer(article)

        submit_article_review(
            article=article,
            decision=ArticleReview.Decision.APPROVED,
            actor=self.reviewer_user,
        )

        with self.assertRaises(ValidationError):
            submit_article_review(
                article=article,
                decision=ArticleReview.Decision.REJECTED,
                feedback="A second decision.",
                actor=self.reviewer_user,
            )

        self.assertEqual(article.reviews.count(), 1)

    def test_article_must_be_under_review(self):
        article = self.create_article()
        article.status = Article.Status.DRAFT
        article.save(update_fields=["status"])

        self.assign_reviewer(article)

        with self.assertRaises(ValidationError):
            submit_article_review(
                article=article,
                decision=ArticleReview.Decision.APPROVED,
                actor=self.reviewer_user,
            )

    def test_invalid_decision_is_rejected(self):
        article = self.create_article()
        self.assign_reviewer(article)

        with self.assertRaises(ValidationError):
            submit_article_review(
                article=article,
                decision="published",
                actor=self.reviewer_user,
            )

        article.refresh_from_db()
        self.assertEqual(article.status, Article.Status.IN_REVIEW)

    def test_review_is_recorded_against_current_round(self):
        article = self.create_article(review_round=4)
        self.assign_reviewer(article)

        review = submit_article_review(
            article=article,
            decision=ArticleReview.Decision.APPROVED,
            actor=self.reviewer_user,
        )

        self.assertEqual(review.review_round, 4)


class ArticlePublicationServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin_user = User.objects.create_superuser(
            username="publication_admin",
            email="publication-admin@example.com",
            password="test-password",
        )

        cls.editor_user = User.objects.create_user(
            username="publication_editor",
            email="publication-editor@example.com",
            password="test-password",
        )

        cls.reviewer_user = User.objects.create_user(
            username="publication_reviewer",
            email="publication-reviewer@example.com",
            password="test-password",
        )

        cls.staff_user = User.objects.create_user(
            username="publication_staff",
            email="publication-staff@example.com",
            password="test-password",
            is_staff=True,
        )

        cls.author_user = User.objects.create_user(
            username="publication_author",
            email="publication-author@example.com",
            password="test-password",
        )

        cls.editor_profile = Profile.objects.create(
            user=cls.editor_user,
            display_name="Publication Editor",
        )

        cls.reviewer_profile = Profile.objects.create(
            user=cls.reviewer_user,
            display_name="Publication Reviewer",
        )

        cls.author_profile = Profile.objects.create(
            user=cls.author_user,
            display_name="Publication Author",
        )

        cls.admin_profile = Profile.objects.create(
            user=cls.admin_user,
            display_name="Publication Administrator",
        )

        cls.division = EditorialDivision.objects.create(
            name="Publication Engineering",
            slug="publication-engineering",
        )

        cls.other_division = EditorialDivision.objects.create(
            name="Publication Research",
            slug="publication-research",
        )

        cls.category = Category.objects.create(
            division=cls.division,
            name="Publication Software",
            slug="publication-software",
        )

        cls.other_category = Category.objects.create(
            division=cls.other_division,
            name="Publication Research Category",
            slug="publication-research-category",
        )

        cls.editorial_assignment = EditorialAssignment.objects.create(
            profile=cls.editor_profile,
            division=cls.division,
            role=EditorialAssignment.Role.DIVISION_EDITOR,
            assigned_by=cls.admin_user,
        )

    def create_approved_article(
        self,
        *,
        division=None,
        category=None,
        organization=None,
        slug="publication-test-article",
        actor=None,
        author=None,
    ):
        actor = actor or self.author_user
        author = author or self.author_profile

        article, _revision = create_article(
            actor=actor,
            author=author,
            division=division or self.division,
            category=category or self.category,
            organization=organization,
            title="Publication Test Article",
            slug=slug,
        )

        article.status = Article.Status.APPROVED
        article.save(update_fields=["status"])

        return article

    def test_division_editor_can_publish_approved_individual_article(self):
        article = self.create_approved_article()

        published = publish_article(
            article=article,
            actor=self.editor_user,
        )

        self.assertEqual(
            published.status,
            Article.Status.PUBLISHED,
        )
        self.assertEqual(published.published_by, self.editor_user)
        self.assertIsNotNone(published.published_at)

    def test_superuser_without_division_editor_appointment_cannot_publish(self):
        article = self.create_approved_article()

        with self.assertRaises(ValidationError):
            publish_article(
                article=article,
                actor=self.admin_user,
            )

        article.refresh_from_db()

        self.assertEqual(article.status, Article.Status.APPROVED)
        self.assertIsNone(article.published_at)
        self.assertIsNone(article.published_by)

    def test_division_editor_can_publish_organizational_article(self):
        organization = create_organization(
            created_by=self.author_user,
            name="Publication Organization",
            slug="publication-organization",
            organization_type=Organization.OrganizationType.COMPANY,
        )

        article = self.create_approved_article(
            organization=organization,
            slug="publication-organization-article",
        )

        published = publish_article(
            article=article,
            actor=self.editor_user,
        )

        self.assertEqual(
            published.status,
            Article.Status.PUBLISHED,
        )

    def test_ordinary_staff_cannot_publish_article(self):
        article = self.create_approved_article()

        with self.assertRaises(ValidationError):
            publish_article(
                article=article,
                actor=self.staff_user,
            )

        article.refresh_from_db()
        self.assertEqual(article.status, Article.Status.APPROVED)
        self.assertIsNone(article.published_at)

    def test_reviewer_cannot_publish_article(self):
        EditorialAssignment.objects.create(
            profile=self.reviewer_profile,
            division=self.division,
            role=EditorialAssignment.Role.REVIEWER,
            assigned_by=self.admin_user,
        )

        article = self.create_approved_article()

        with self.assertRaises(ValidationError):
            publish_article(
                article=article,
                actor=self.reviewer_user,
            )

        article.refresh_from_db()
        self.assertEqual(article.status, Article.Status.APPROVED)

    def test_editor_cannot_publish_article_in_another_division(self):
        article = self.create_approved_article(
            division=self.other_division,
            category=self.other_category,
            slug="publication-other-division-article",
        )

        with self.assertRaises(ValidationError):
            publish_article(
                article=article,
                actor=self.editor_user,
            )

        article.refresh_from_db()
        self.assertEqual(article.status, Article.Status.APPROVED)

    def test_revoked_division_editor_cannot_publish(self):
        article = self.create_approved_article()

        self.editorial_assignment.revoked_at = timezone.now()
        self.editorial_assignment.revoked_by = self.admin_user
        self.editorial_assignment.save(update_fields=["revoked_at", "revoked_by"])

        with self.assertRaises(ValidationError):
            publish_article(
                article=article,
                actor=self.editor_user,
            )

        article.refresh_from_db()
        self.assertEqual(article.status, Article.Status.APPROVED)

    def test_unapproved_article_cannot_be_published(self):
        article, _revision = create_article(
            actor=self.author_user,
            author=self.author_profile,
            division=self.division,
            category=self.category,
            title="Unapproved Article",
            slug="publication-unapproved-article",
        )

        with self.assertRaises(ValidationError):
            publish_article(
                article=article,
                actor=self.editor_user,
            )

        article.refresh_from_db()
        self.assertEqual(article.status, Article.Status.DRAFT)
        self.assertIsNone(article.published_at)

    def test_inactive_division_cannot_publish_article(self):
        article = self.create_approved_article()

        self.division.is_active = False
        self.division.save(update_fields=["is_active"])

        with self.assertRaises(ValidationError):
            publish_article(
                article=article,
                actor=self.admin_user,
            )

        article.refresh_from_db()
        self.assertEqual(article.status, Article.Status.APPROVED)

    def test_article_cannot_be_published_twice(self):
        article = self.create_approved_article()

        publish_article(
            article=article,
            actor=self.editor_user,
        )

        with self.assertRaises(ValidationError):
            publish_article(
                article=article,
                actor=self.editor_user,
            )

        article.refresh_from_db()
        self.assertEqual(article.status, Article.Status.PUBLISHED)

    def test_publication_requires_authenticated_actor(self):
        article = self.create_approved_article()

        with self.assertRaises(ValidationError):
            publish_article(
                article=article,
                actor=None,
            )

        article.refresh_from_db()
        self.assertEqual(article.status, Article.Status.APPROVED)

    def test_article_author_cannot_publish_own_article(self):
        article = self.create_approved_article()

        with self.assertRaises(ValidationError):
            publish_article(
                article=article,
                actor=self.author_user,
            )

        article.refresh_from_db()
        self.assertEqual(article.status, Article.Status.APPROVED)
        self.assertIsNone(article.published_at)
        self.assertIsNone(article.published_by)

    def test_division_editor_cannot_publish_own_article(self):
        EditorialAssignment.objects.create(
            profile=self.author_profile,
            division=self.division,
            role=EditorialAssignment.Role.DIVISION_EDITOR,
            assigned_by=self.admin_user,
        )

        article = self.create_approved_article()

        with self.assertRaises(ValidationError):
            publish_article(
                article=article,
                actor=self.author_user,
            )

        article.refresh_from_db()
        self.assertEqual(article.status, Article.Status.APPROVED)
        self.assertIsNone(article.published_at)

    def test_superuser_cannot_publish_own_article(self):
        article = self.create_approved_article(
            actor=self.admin_user,
            author=self.admin_profile,
            slug="administrator-authored-article",
        )

        with self.assertRaises(ValidationError):
            publish_article(
                article=article,
                actor=self.admin_user,
            )

        article.refresh_from_db()
        self.assertEqual(article.status, Article.Status.APPROVED)
        self.assertIsNone(article.published_at)


class EditorialWorkspaceViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            username="workspace_admin",
            email="workspace-admin@example.com",
            password="test-password",
        )
        GovernanceAssignment.objects.create(
            user=cls.admin,
            role=GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR,
            assigned_by=cls.admin,
        )
        cls.editor_user = User.objects.create_user(
            username="workspace_editor",
            email="workspace-editor@example.com",
            password="test-password",
        )
        cls.reviewer_user = User.objects.create_user(
            username="workspace_reviewer",
            email="workspace-reviewer@example.com",
            password="test-password",
        )
        cls.other_reviewer_user = User.objects.create_user(
            username="workspace_other_reviewer",
            email="workspace-other-reviewer@example.com",
            password="test-password",
        )
        cls.author_user = User.objects.create_user(
            username="workspace_author",
            email="workspace-author@example.com",
            password="test-password",
        )
        cls.outsider_user = User.objects.create_user(
            username="workspace_outsider",
            email="workspace-outsider@example.com",
            password="test-password",
        )
        cls.staff_user = User.objects.create_user(
            username="workspace_staff",
            email="workspace-staff@example.com",
            password="test-password",
            is_staff=True,
        )

        cls.editor_profile = Profile.objects.create(
            user=cls.editor_user,
            display_name="Workspace Editor",
        )
        cls.reviewer_profile = Profile.objects.create(
            user=cls.reviewer_user,
            display_name="Workspace Reviewer",
        )
        cls.other_reviewer_profile = Profile.objects.create(
            user=cls.other_reviewer_user,
            display_name="Other Workspace Reviewer",
        )
        cls.author_profile = Profile.objects.create(
            user=cls.author_user,
            display_name="Workspace Author",
        )

        cls.division = EditorialDivision.objects.create(
            name="Workspace Engineering",
            slug="workspace-engineering",
        )
        cls.other_division = EditorialDivision.objects.create(
            name="Workspace Research",
            slug="workspace-research",
        )

        cls.category = Category.objects.create(
            division=cls.division,
            name="Workspace Software",
            slug="workspace-software",
        )
        cls.other_category = Category.objects.create(
            division=cls.other_division,
            name="Workspace Research Category",
            slug="workspace-research-category",
        )

        EditorialAssignment.objects.create(
            profile=cls.editor_profile,
            division=cls.division,
            role=EditorialAssignment.Role.DIVISION_EDITOR,
            assigned_by=cls.admin,
        )
        EditorialAssignment.objects.create(
            profile=cls.reviewer_profile,
            division=cls.division,
            role=EditorialAssignment.Role.REVIEWER,
            assigned_by=cls.admin,
        )
        EditorialAssignment.objects.create(
            profile=cls.other_reviewer_profile,
            division=cls.other_division,
            role=EditorialAssignment.Role.REVIEWER,
            assigned_by=cls.admin,
        )

    def create_article(
        self,
        *,
        status=Article.Status.IN_REVIEW,
        division=None,
        category=None,
        slug=None,
    ):
        division = division or self.division
        category = category or (
            self.category if division.pk == self.division.pk else self.other_category
        )

        return Article.objects.create(
            author=self.author_profile,
            division=division,
            category=category,
            title=f"Editorial Workspace Article {Article.objects.count() + 1}",
            slug=slug or f"workspace-article-{Article.objects.count()}",
            summary="A test article summary.",
            body="A test article body.",
            status=status,
            current_review_round=1,
        )

    def assign_reviewer(self, article, reviewer=None):
        return ArticleReviewAssignment.objects.create(
            article=article,
            review_round=article.current_review_round,
            reviewer=reviewer or self.reviewer_profile,
            assigned_by=self.admin,
        )

    def editorial_article_url(self, article):
        return reverse(
            "publishing_workspace:editorial-article",
            kwargs={"article_id": article.pk},
        )

    def test_anonymous_user_is_redirected_from_editorial_desk(self):
        response = self.client.get(reverse("publishing_workspace:editorial"))

        self.assertEqual(response.status_code, 302)

    def test_ordinary_staff_cannot_view_editorial_desk_articles(self):
        article = self.create_article()
        self.client.force_login(self.staff_user)

        response = self.client.get(reverse("publishing_workspace:editorial"))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, article.title)
        self.assertEqual(response.context["total_articles"], 0)

    def test_division_editor_sees_articles_in_own_division(self):
        article = self.create_article()
        outside_article = self.create_article(
            division=self.other_division,
        )
        self.client.force_login(self.editor_user)

        response = self.client.get(reverse("publishing_workspace:editorial"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, article.title)
        self.assertNotContains(response, outside_article.title)

    def test_reviewer_sees_only_articles_assigned_to_current_round(self):
        assigned_article = self.create_article()
        unassigned_article = self.create_article()
        self.assign_reviewer(assigned_article)

        self.client.force_login(self.reviewer_user)

        response = self.client.get(reverse("publishing_workspace:editorial"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, assigned_article.title)
        self.assertNotContains(response, unassigned_article.title)

    def test_user_cannot_open_article_outside_editorial_scope(self):
        article = self.create_article()
        self.client.force_login(self.outsider_user)

        response = self.client.get(self.editorial_article_url(article))

        self.assertEqual(response.status_code, 404)

    def test_division_editor_can_open_article_in_own_division(self):
        article = self.create_article()
        self.client.force_login(self.editor_user)

        response = self.client.get(self.editorial_article_url(article))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, article.title)
        self.assertTrue(response.context["can_assign_reviewer"])

    def test_editor_can_assign_appointed_reviewer(self):
        article = self.create_article()
        self.client.force_login(self.editor_user)

        response = self.client.post(
            self.editorial_article_url(article),
            {
                "action": "assign_reviewer",
                "reviewer": self.reviewer_profile.pk,
            },
        )

        self.assertRedirects(
            response,
            self.editorial_article_url(article),
        )
        self.assertTrue(
            ArticleReviewAssignment.objects.filter(
                article=article,
                review_round=article.current_review_round,
                reviewer=self.reviewer_profile,
                assigned_by=self.editor_user,
            ).exists()
        )

    def test_editor_cannot_assign_reviewer_from_another_division(self):
        article = self.create_article()
        self.client.force_login(self.editor_user)

        response = self.client.post(
            self.editorial_article_url(article),
            {
                "action": "assign_reviewer",
                "reviewer": self.other_reviewer_profile.pk,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            ArticleReviewAssignment.objects.filter(
                article=article,
            ).exists()
        )

    def test_reviewer_cannot_assign_another_reviewer(self):
        article = self.create_article()
        self.assign_reviewer(article)

        self.client.force_login(self.reviewer_user)

        response = self.client.post(
            self.editorial_article_url(article),
            {
                "action": "assign_reviewer",
                "reviewer": self.other_reviewer_profile.pk,
            },
        )

        self.assertRedirects(
            response,
            self.editorial_article_url(article),
        )

        self.assertEqual(
            ArticleReviewAssignment.objects.filter(
                article=article,
            ).count(),
            1,
        )

    def test_assigned_reviewer_can_submit_approval(self):
        article = self.create_article()
        self.assign_reviewer(article)
        self.client.force_login(self.reviewer_user)

        response = self.client.post(
            self.editorial_article_url(article),
            {
                "action": "submit_review",
                "decision": ArticleReview.Decision.APPROVED,
                "feedback": "The article meets the editorial standard.",
            },
        )

        self.assertRedirects(
            response,
            self.editorial_article_url(article),
        )

        article.refresh_from_db()
        self.assertEqual(article.status, Article.Status.APPROVED)

        self.assertTrue(
            ArticleReview.objects.filter(
                article=article,
                review_round=1,
                reviewer=self.reviewer_profile,
                decision=ArticleReview.Decision.APPROVED,
            ).exists()
        )

    def test_unassigned_reviewer_cannot_submit_decision(self):
        article = self.create_article()
        self.client.force_login(self.reviewer_user)

        response = self.client.post(
            self.editorial_article_url(article),
            {
                "action": "submit_review",
                "decision": ArticleReview.Decision.APPROVED,
                "feedback": "",
            },
        )

        self.assertEqual(response.status_code, 404)

        article.refresh_from_db()
        self.assertEqual(article.status, Article.Status.IN_REVIEW)
        self.assertFalse(ArticleReview.objects.filter(article=article).exists())

    def test_revision_request_requires_feedback(self):
        article = self.create_article()
        self.assign_reviewer(article)
        self.client.force_login(self.reviewer_user)

        response = self.client.post(
            self.editorial_article_url(article),
            {
                "action": "submit_review",
                "decision": ArticleReview.Decision.REVISION_REQUESTED,
                "feedback": "",
            },
        )

        self.assertEqual(response.status_code, 200)

        article.refresh_from_db()
        self.assertEqual(article.status, Article.Status.IN_REVIEW)
        self.assertFalse(ArticleReview.objects.filter(article=article).exists())

    def test_division_editor_can_publish_approved_article(self):
        article = self.create_article(
            status=Article.Status.APPROVED,
        )
        self.client.force_login(self.editor_user)

        response = self.client.post(
            self.editorial_article_url(article),
            {"action": "publish"},
        )

        self.assertRedirects(
            response,
            self.editorial_article_url(article),
        )

        article.refresh_from_db()
        self.assertEqual(article.status, Article.Status.PUBLISHED)
        self.assertEqual(article.published_by, self.editor_user)
        self.assertIsNotNone(article.published_at)

    def test_division_editor_cannot_publish_article_from_another_division(self):
        article = self.create_article(
            status=Article.Status.APPROVED,
            division=self.other_division,
        )
        self.client.force_login(self.editor_user)

        response = self.client.post(
            self.editorial_article_url(article),
            {"action": "publish"},
        )

        self.assertEqual(response.status_code, 404)

        article.refresh_from_db()
        self.assertEqual(article.status, Article.Status.APPROVED)
        self.assertIsNone(article.published_at)

    def test_author_cannot_publish_own_approved_article(self):
        article = self.create_article(
            status=Article.Status.APPROVED,
        )
        self.client.force_login(self.author_user)

        response = self.client.post(
            self.editorial_article_url(article),
            {"action": "publish"},
        )

        self.assertEqual(response.status_code, 404)

        article.refresh_from_db()
        self.assertEqual(article.status, Article.Status.APPROVED)
        self.assertIsNone(article.published_at)

    def editorial_administration_url(self):
        return reverse("publishing_workspace:editorial-administration")

    def test_governance_administrator_can_view_editorial_administration(self):
        self.client.force_login(self.admin)

        response = self.client.get(self.editorial_administration_url())

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["is_governance_administrator"])
        self.assertEqual(
            response.context["assignments"].count(),
            EditorialAssignment.objects.count(),
        )

    def test_division_editor_sees_only_own_division_assignments(self):
        self.client.force_login(self.editor_user)

        response = self.client.get(self.editorial_administration_url())

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["is_governance_administrator"])

        assignments = response.context["assignments"]

        self.assertTrue(assignments.exists())
        self.assertTrue(
            all(
                assignment.division_id == self.division.pk for assignment in assignments
            )
        )
        self.assertNotContains(response, self.other_division.name)

    def test_governance_administrator_can_appoint_division_editor(self):
        self.client.force_login(self.admin)

        response = self.client.post(
            self.editorial_administration_url(),
            {
                "action": "assign",
                "division": self.other_division.pk,
                "profile": self.author_profile.pk,
                "role": EditorialAssignment.Role.DIVISION_EDITOR,
            },
        )

        self.assertRedirects(
            response,
            self.editorial_administration_url(),
        )

        self.assertTrue(
            EditorialAssignment.objects.filter(
                profile=self.author_profile,
                division=self.other_division,
                role=EditorialAssignment.Role.DIVISION_EDITOR,
                assigned_by=self.admin,
                revoked_at__isnull=True,
            ).exists()
        )

    def test_governance_administrator_cannot_appoint_reviewer(self):
        self.client.force_login(self.admin)

        response = self.client.post(
            self.editorial_administration_url(),
            {
                "action": "assign",
                "division": self.other_division.pk,
                "profile": self.author_profile.pk,
                "role": EditorialAssignment.Role.REVIEWER,
            },
        )

        self.assertEqual(response.status_code, 200)

        self.assertFalse(
            EditorialAssignment.objects.filter(
                profile=self.author_profile,
                division=self.other_division,
                role=EditorialAssignment.Role.REVIEWER,
                revoked_at__isnull=True,
            ).exists()
        )

    def test_division_editor_can_appoint_reviewer_in_own_division(self):
        self.client.force_login(self.editor_user)

        response = self.client.post(
            self.editorial_administration_url(),
            {
                "action": "assign",
                "division": self.division.pk,
                "profile": self.author_profile.pk,
                "role": EditorialAssignment.Role.REVIEWER,
            },
        )

        self.assertRedirects(
            response,
            self.editorial_administration_url(),
        )

        self.assertTrue(
            EditorialAssignment.objects.filter(
                profile=self.author_profile,
                division=self.division,
                role=EditorialAssignment.Role.REVIEWER,
                assigned_by=self.editor_user,
                revoked_at__isnull=True,
            ).exists()
        )

    def test_division_editor_cannot_appoint_another_division_editor(self):
        self.client.force_login(self.editor_user)

        response = self.client.post(
            self.editorial_administration_url(),
            {
                "action": "assign",
                "division": self.division.pk,
                "profile": self.author_profile.pk,
                "role": EditorialAssignment.Role.DIVISION_EDITOR,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            EditorialAssignment.objects.filter(
                profile=self.author_profile,
                role=EditorialAssignment.Role.DIVISION_EDITOR,
                revoked_at__isnull=True,
            ).exists()
        )

    def test_division_editor_cannot_manage_another_division(self):
        self.client.force_login(self.editor_user)

        response = self.client.post(
            self.editorial_administration_url(),
            {
                "action": "assign",
                "division": self.other_division.pk,
                "profile": self.author_profile.pk,
                "role": EditorialAssignment.Role.REVIEWER,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            EditorialAssignment.objects.filter(
                profile=self.author_profile,
                division=self.other_division,
                role=EditorialAssignment.Role.REVIEWER,
                revoked_at__isnull=True,
            ).exists()
        )

    def test_division_editor_can_revoke_reviewer_appointment_and_preserve_history(self):
        assignment = EditorialAssignment.objects.get(
            profile=self.reviewer_profile,
            division=self.division,
            role=EditorialAssignment.Role.REVIEWER,
            revoked_at__isnull=True,
        )

        self.client.force_login(self.editor_user)

        response = self.client.post(
            self.editorial_administration_url(),
            {
                "action": "revoke",
                "assignment_id": assignment.pk,
            },
        )

        self.assertRedirects(
            response,
            self.editorial_administration_url(),
        )

        assignment.refresh_from_db()

        self.assertFalse(assignment.is_active)
        self.assertIsNotNone(assignment.revoked_at)
        self.assertEqual(assignment.revoked_by, self.editor_user)

    def test_ordinary_contributor_cannot_access_administration(self):
        self.client.force_login(self.author_user)

        response = self.client.get(self.editorial_administration_url())

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response.url,
            reverse("publishing_workspace:dashboard"),
        )

    def test_reviewer_cannot_access_administration(self):
        self.client.force_login(self.reviewer_user)

        response = self.client.get(self.editorial_administration_url())

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response.url,
            reverse("publishing_workspace:dashboard"),
        )

    def test_author_can_open_own_article_while_in_review(self):
        article = self.create_article(
            status=Article.Status.IN_REVIEW,
        )

        self.client.force_login(self.author_user)

        response = self.client.get(
            self.editorial_article_url(article),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, article.title)
        self.assertContains(response, "Review history")
        self.assertFalse(response.context["can_review"])
        self.assertFalse(response.context["can_assign_reviewer"])
        self.assertFalse(response.context["can_publish"])

    def test_author_can_read_review_feedback(self):
        article = self.create_article(
            status=Article.Status.APPROVED,
        )

        ArticleReview.objects.create(
            article=article,
            review_round=1,
            reviewer=self.reviewer_profile,
            decision=ArticleReview.Decision.APPROVED,
            feedback="The article meets the editorial standard.",
        )

        self.client.force_login(self.author_user)

        response = self.client.get(
            self.editorial_article_url(article),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "The article meets the editorial standard.",
        )

    def test_author_cannot_submit_editorial_actions_from_read_view(self):
        article = self.create_article(
            status=Article.Status.IN_REVIEW,
        )

        self.client.force_login(self.author_user)

        response = self.client.post(
            self.editorial_article_url(article),
            {
                "action": "submit_review",
                "decision": ArticleReview.Decision.APPROVED,
                "feedback": "Unauthorized approval.",
            },
        )

        self.assertEqual(response.status_code, 404)

        article.refresh_from_db()

        self.assertEqual(article.status, Article.Status.IN_REVIEW)
        self.assertFalse(
            ArticleReview.objects.filter(article=article).exists()
        )

    def test_assigned_reviewer_can_open_assigned_article(self):
        article = self.create_article()
        self.assign_reviewer(article)

        self.client.force_login(self.reviewer_user)

        response = self.client.get(
            self.editorial_article_url(article),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, article.title)
        self.assertTrue(response.context["can_review"])

    def test_contributor_dashboard_links_submitted_articles(self):
        article = self.create_article(
            status=Article.Status.IN_REVIEW,
        )

        self.client.force_login(self.author_user)

        response = self.client.get(
            reverse("publishing_workspace:dashboard"),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            self.editorial_article_url(article),
        )

    def test_division_editor_sees_editorial_navigation(self):
        self.client.force_login(self.editor_user)

        response = self.client.get(
            reverse("publishing_workspace:dashboard"),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            reverse("publishing_workspace:editorial"),
        )
        self.assertContains(
            response,
            reverse("publishing_workspace:editorial-administration"),
        )

    def test_reviewer_sees_editorial_desk_navigation(self):
        self.client.force_login(self.reviewer_user)

        response = self.client.get(
            reverse("publishing_workspace:dashboard"),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            reverse("publishing_workspace:editorial"),
        )


class RejectedArticleRecoveryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.editor_user = User.objects.create_user(
            username="recovery_editor",
            email="recovery-editor@example.com",
            password="test-password",
        )
        cls.author_user = User.objects.create_user(
            username="recovery_author",
            email="recovery-author@example.com",
            password="test-password",
        )
        cls.reviewer_user = User.objects.create_user(
            username="recovery_reviewer",
            email="recovery-reviewer@example.com",
            password="test-password",
        )
        cls.outsider_user = User.objects.create_user(
            username="recovery_outsider",
            email="recovery-outsider@example.com",
            password="test-password",
        )

        cls.editor_profile = Profile.objects.create(
            user=cls.editor_user,
            display_name="Recovery Editor",
        )
        cls.author_profile = Profile.objects.create(
            user=cls.author_user,
            display_name="Recovery Author",
        )
        cls.reviewer_profile = Profile.objects.create(
            user=cls.reviewer_user,
            display_name="Recovery Reviewer",
        )
        cls.outsider_profile = Profile.objects.create(
            user=cls.outsider_user,
            display_name="Recovery Outsider",
        )

        cls.division = EditorialDivision.objects.get(
            slug="engineering-technology",
        )

        cls.category = Category.objects.create(
            division=cls.division,
            name="Recovery Testing",
            slug="recovery-testing",
        )

        EditorialAssignment.objects.create(
            profile=cls.editor_profile,
            division=cls.division,
            role=EditorialAssignment.Role.DIVISION_EDITOR,
            assigned_by=cls.editor_user,
        )

    def create_rejected_article(self):
        article, initial_revision = create_article(
            actor=self.author_user,
            author=self.author_profile,
            division=self.division,
            category=self.category,
            title="Article Awaiting Recovery",
            slug="article-awaiting-recovery",
            summary="Original summary.",
            body="Original article content.",
            change_summary="Initial submission.",
        )

        article.status = Article.Status.REJECTED
        article.current_review_round = 1
        article.save(
            update_fields=[
                "status",
                "current_review_round",
                "updated_at",
            ]
        )

        assignment = ArticleReviewAssignment.objects.create(
            article=article,
            review_round=1,
            reviewer=self.reviewer_profile,
            assigned_by=self.editor_user,
        )

        review = ArticleReview.objects.create(
            article=article,
            review_round=1,
            reviewer=self.reviewer_profile,
            decision=ArticleReview.Decision.REJECTED,
            feedback="The methodology requires substantial clarification.",
        )

        return article, initial_revision, assignment, review

    def test_division_editor_can_return_rejected_article_for_revision(self):
        article, _, _, review = self.create_rejected_article()

        updated_article, event = return_rejected_article_for_revision(
            article=article,
            actor=self.editor_user,
            note="Please clarify the methodology and supporting evidence.",
        )

        self.assertEqual(
            updated_article.status,
            Article.Status.REVISION_REQUESTED,
        )
        self.assertEqual(event.article, article)
        self.assertEqual(event.actor, self.editor_user)
        self.assertEqual(
            event.event_type,
            ArticleWorkflowEvent.EventType.RETURNED_FOR_REVISION,
        )
        self.assertEqual(event.from_status, Article.Status.REJECTED)
        self.assertEqual(
            event.to_status,
            Article.Status.REVISION_REQUESTED,
        )
        self.assertEqual(event.review_round, 1)

        review.refresh_from_db()

        self.assertEqual(
            review.decision,
            ArticleReview.Decision.REJECTED,
        )
        self.assertEqual(
            review.feedback,
            "The methodology requires substantial clarification.",
        )

    def test_original_review_and_assignment_are_preserved(self):
        article, _, assignment, review = self.create_rejected_article()

        return_rejected_article_for_revision(
            article=article,
            actor=self.editor_user,
            note="Please address the review feedback.",
        )

        self.assertTrue(
            ArticleReview.objects.filter(
                pk=review.pk,
                decision=ArticleReview.Decision.REJECTED,
                review_round=1,
            ).exists()
        )

        self.assertTrue(
            ArticleReviewAssignment.objects.filter(
                pk=assignment.pk,
                review_round=1,
            ).exists()
        )

    def test_ordinary_contributor_cannot_return_rejected_article(self):
        article, _, _, _ = self.create_rejected_article()

        with self.assertRaises(ValidationError):
            return_rejected_article_for_revision(
                article=article,
                actor=self.outsider_user,
                note="Please revise this article.",
            )

        article.refresh_from_db()
        self.assertEqual(article.status, Article.Status.REJECTED)

        self.assertFalse(ArticleWorkflowEvent.objects.filter(article=article).exists())

    def test_reviewer_cannot_return_rejected_article(self):
        article, _, _, _ = self.create_rejected_article()

        with self.assertRaises(ValidationError):
            return_rejected_article_for_revision(
                article=article,
                actor=self.reviewer_user,
                note="Please revise this article.",
            )

        article.refresh_from_db()
        self.assertEqual(article.status, Article.Status.REJECTED)

    def test_editor_cannot_return_article_from_another_division(self):
        other_division = EditorialDivision.objects.create(
            name="Recovery Research",
            slug="recovery-research",
        )

        other_category = Category.objects.create(
            division=other_division,
            name="Recovery Research Category",
            slug="recovery-research-category",
        )

        article, _ = create_article(
            actor=self.author_user,
            author=self.author_profile,
            division=other_division,
            category=other_category,
            title="Article in Another Division",
            slug="article-in-another-recovery-division",
        )

        article.status = Article.Status.REJECTED
        article.current_review_round = 1
        article.save(
            update_fields=[
                "status",
                "current_review_round",
                "updated_at",
            ]
        )

        with self.assertRaises(ValidationError):
            return_rejected_article_for_revision(
                article=article,
                actor=self.editor_user,
                note="Please revise this article.",
            )

    def test_return_requires_a_meaningful_note(self):
        article, _, _, _ = self.create_rejected_article()

        with self.assertRaises(ValidationError):
            return_rejected_article_for_revision(
                article=article,
                actor=self.editor_user,
                note="   ",
            )

        article.refresh_from_db()
        self.assertEqual(article.status, Article.Status.REJECTED)

    def test_only_rejected_articles_can_be_returned(self):
        article, _, _, _ = self.create_rejected_article()

        article.status = Article.Status.DRAFT
        article.save(update_fields=["status", "updated_at"])

        with self.assertRaises(ValidationError):
            return_rejected_article_for_revision(
                article=article,
                actor=self.editor_user,
                note="Please revise this article.",
            )

        self.assertFalse(ArticleWorkflowEvent.objects.filter(article=article).exists())

    def test_author_can_revise_and_resubmit_after_editor_return(self):
        article, initial_revision, assignment, review = self.create_rejected_article()

        article, event = return_rejected_article_for_revision(
            article=article,
            actor=self.editor_user,
            note="Clarify the methodology and provide supporting evidence.",
        )

        article, new_revision = save_article(
            article=article,
            actor=self.author_user,
            title="Article Awaiting Recovery u2014 Revised",
            slug=article.slug,
            division=self.division,
            category=self.category,
            summary="Revised summary.",
            body="Revised article content with additional evidence.",
            change_summary="Addressed editorial feedback.",
        )

        self.assertEqual(article.status, Article.Status.DRAFT)
        self.assertEqual(new_revision.revision_number, 2)
        self.assertEqual(new_revision.created_by, self.author_profile)
        self.assertEqual(article.revisions.count(), 2)

        self.assertEqual(initial_revision.revision_number, 1)
        self.assertEqual(
            initial_revision.body,
            "Original article content.",
        )

        article = submit_article_for_review(
            article=article,
            actor=self.author_user,
        )

        self.assertEqual(article.status, Article.Status.IN_REVIEW)
        self.assertEqual(article.current_review_round, 2)

        # The original editorial decision remains unchanged.
        review.refresh_from_db()
        self.assertEqual(
            review.decision,
            ArticleReview.Decision.REJECTED,
        )
        self.assertEqual(review.review_round, 1)

        # The original assignment remains part of the historical record.
        self.assertTrue(
            ArticleReviewAssignment.objects.filter(
                pk=assignment.pk,
                review_round=1,
            ).exists()
        )

        # The editor's recovery action remains recorded.
        self.assertTrue(
            ArticleWorkflowEvent.objects.filter(
                pk=event.pk,
                article=article,
                review_round=1,
            ).exists()
        )

        self.assertEqual(article.revisions.count(), 2)


class PublicArticleAuthorVisibilityTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.public_user = User.objects.create_user(
            username="publicauthor",
            email="publicauthor@example.com",
            password="test-password",
        )

        cls.private_user = User.objects.create_user(
            username="privateauthor",
            email="privateauthor@example.com",
            password="test-password",
        )

        cls.public_profile = Profile.objects.create(
            user=cls.public_user,
            display_name="Public Contributor",
            is_public=True,
        )

        cls.private_profile = Profile.objects.create(
            user=cls.private_user,
            display_name="Private Contributor",
            is_public=False,
        )

        cls.division = EditorialDivision.objects.get(
            slug="engineering-technology",
        )

        cls.category = Category.objects.create(
            division=cls.division,
            name="Author Visibility",
            slug="author-visibility",
        )

        cls.public_article = cls.create_published_article(
            author=cls.public_profile,
            publisher=cls.public_user,
            title="Public Author Article",
            slug="public-author-article",
        )

        cls.private_article = cls.create_published_article(
            author=cls.private_profile,
            publisher=cls.public_user,
            title="Private Author Article",
            slug="private-author-article",
        )

    @classmethod
    def create_published_article(
        cls,
        *,
        author,
        publisher,
        title,
        slug,
    ):
        return Article.objects.create(
            author=author,
            division=cls.division,
            category=cls.category,
            title=title,
            slug=slug,
            summary="Author visibility test.",
            body="Test publication content.",
            status=Article.Status.PUBLISHED,
            published_at=timezone.now() - timedelta(days=1),
            published_by=publisher,
        )

    def test_public_author_links_to_contributor_profile_on_article_detail(self):
        response = self.client.get(
            reverse(
                "publishing:article-detail",
                kwargs={"slug": self.public_article.slug},
            )
        )

        profile_url = reverse(
            "profiles:public_detail",
            kwargs={"username": self.public_user.username},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Public Contributor")
        self.assertContains(response, f'href="{profile_url}"')

    def test_private_author_is_not_linked_on_article_detail(self):
        response = self.client.get(
            reverse(
                "publishing:article-detail",
                kwargs={"slug": self.private_article.slug},
            )
        )

        profile_url = reverse(
            "profiles:public_detail",
            kwargs={"username": self.private_user.username},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Private Contributor")
        self.assertNotContains(response, f'href="{profile_url}"')

    def test_private_author_published_article_remains_accessible(self):
        response = self.client.get(
            reverse(
                "publishing:article-detail",
                kwargs={"slug": self.private_article.slug},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Private Author Article")

    def test_article_list_links_only_public_contributors(self):
        response = self.client.get(reverse("publishing:article-list"))

        public_profile_url = reverse(
            "profiles:public_detail",
            kwargs={"username": self.public_user.username},
        )

        private_profile_url = reverse(
            "profiles:public_detail",
            kwargs={"username": self.private_user.username},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Public Contributor")
        self.assertContains(
            response,
            f'href="{public_profile_url}"',
        )
        self.assertContains(response, "Private Contributor")
        self.assertNotContains(
            response,
            f'href="{private_profile_url}"',
        )
