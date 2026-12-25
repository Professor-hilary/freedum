
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.utils import timezone

from community.models import (
    Bookmark,
    Comment,
    Follow,
    Notification,
    Reaction,
)
from community.services import (
    DELETED_COMMENT_TEXT,
    add_bookmark,
    add_reaction,
    create_comment,
    delete_comment,
    edit_comment,
    follow_organization,
    follow_profile,
    get_notifications,
    mark_all_notifications_read,
    mark_notification_read,
    notify_article_published,
    notify_project_published,
    remove_bookmark,
    remove_reaction,
    unfollow,
)
from organizations.models import Membership, Organization
from portfolio.models import Project
from profiles.models import Profile
from publishing.models import Article
from taxonomy.models import Category, EditorialDivision


User = get_user_model()


class CommunityServiceTestCase(TestCase):
    password = "test-password-123"

    def create_user(self, username, *, is_active=True):
        return User.objects.create_user(
            username=username,
            email=f"{username}@example.com",
            password=self.password,
            is_active=is_active,
        )

    def create_profile(self, user, *, is_public=True):
        return Profile.objects.create(
            user=user,
            display_name=user.username,
            is_public=is_public,
        )

    def create_organization(self, creator):
        return Organization.objects.create(
            name="Test Organization",
            slug="test-organization",
            organization_type=Organization.OrganizationType.COMPANY,
            created_by=creator,
        )

    def add_organization_member(
        self,
        organization,
        user,
        *,
        role=Membership.Role.MEMBER,
    ):
        return Membership.objects.create(
            organization=organization,
            user=user,
            role=role,
            status=Membership.Status.ACTIVE,
            joined_at=timezone.now(),
        )

    def create_project(
        self,
        creator_profile,
        *,
        organization=None,
        visibility=Project.Visibility.PUBLIC,
        slug="test-project",
    ):
        return Project.objects.create(
            creator=creator_profile,
            organization=organization,
            division=self.division,
            title="Test Project",
            slug=slug,
            visibility=visibility,
            published_at=(
                timezone.now()
                if visibility == Project.Visibility.PUBLIC
                else None
            ),
            published_by=(
                creator_profile.user
                if visibility == Project.Visibility.PUBLIC
                else None
            ),
        )

    def create_published_article(self, author_profile, *, organization=None):
        return Article.objects.create(
            author=author_profile,
            organization=organization,
            division=self.division,
            category=self.category,
            title="Published Test Article",
            slug=f"published-article-{author_profile.user_id}",
            summary="Test summary",
            body="# Published article",
            status=Article.Status.PUBLISHED,
            published_at=timezone.now(),
            published_by=author_profile.user,
        )

    def setUp(self):
        self.division = EditorialDivision.objects.get(
            slug="engineering-technology"
        )
        self.category = Category.objects.create(
            division=self.division,
            name="Software",
            slug="software",
        )

        self.alice = self.create_user("alice")
        self.bob = self.create_user("bob")
        self.carol = self.create_user("carol")
        self.inactive = self.create_user("inactive", is_active=False)

        self.alice_profile = self.create_profile(self.alice)
        self.bob_profile = self.create_profile(self.bob)
        self.carol_profile = self.create_profile(self.carol)
        self.inactive_profile = self.create_profile(self.inactive)

        self.project = self.create_project(self.alice_profile)
        self.article = self.create_published_article(self.alice_profile)


class CommentServiceTests(CommunityServiceTestCase):
    def test_create_article_comment_and_notify_author(self):
        comment = create_comment(
            actor=self.bob,
            article=self.article,
            body="A useful contribution.",
        )

        self.assertEqual(comment.author, self.bob_profile)
        self.assertEqual(comment.body, "A useful contribution.")
        self.assertEqual(comment.article, self.article)

        notification = Notification.objects.get(
            recipient=self.alice,
            comment=comment,
        )
        self.assertEqual(
            notification.event_type,
            Notification.EventType.COMMENT,
        )

    def test_create_project_comment_and_notify_creator(self):
        comment = create_comment(
            actor=self.bob,
            project=self.project,
            body="Interesting project.",
        )

        self.assertTrue(
            Notification.objects.filter(
                recipient=self.alice,
                comment=comment,
                event_type=Notification.EventType.COMMENT,
            ).exists()
        )

    def test_comment_author_does_not_receive_self_notification(self):
        create_comment(
            actor=self.alice,
            article=self.article,
            body="My own comment.",
        )

        self.assertFalse(
            Notification.objects.filter(
                recipient=self.alice,
                event_type=Notification.EventType.COMMENT,
            ).exists()
        )

    def test_create_one_level_reply(self):
        parent = create_comment(
            actor=self.alice,
            article=self.article,
            body="Original comment.",
        )

        reply = create_comment(
            actor=self.bob,
            article=self.article,
            parent=parent,
            body="A reply.",
        )

        self.assertEqual(reply.parent, parent)
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.alice,
                comment=reply,
                event_type=Notification.EventType.REPLY,
            ).exists()
        )

    def test_reply_to_reply_is_rejected(self):
        parent = create_comment(
            actor=self.alice,
            article=self.article,
            body="Parent.",
        )
        reply = create_comment(
            actor=self.bob,
            article=self.article,
            parent=parent,
            body="Reply.",
        )

        with self.assertRaises(ValidationError):
            create_comment(
                actor=self.carol,
                article=self.article,
                parent=reply,
                body="Nested reply.",
            )

    def test_reply_to_deleted_comment_is_rejected(self):
        parent = create_comment(
            actor=self.alice,
            article=self.article,
            body="Parent.",
        )
        delete_comment(actor=self.alice, comment=parent)

        with self.assertRaises(ValidationError):
            create_comment(
                actor=self.bob,
                article=self.article,
                parent=parent,
                body="Reply.",
            )

    def test_reply_cannot_change_content_target(self):
        other_article = self.create_published_article(self.bob_profile)
        parent = create_comment(
            actor=self.alice,
            article=self.article,
            body="Parent.",
        )

        with self.assertRaises(ValidationError):
            create_comment(
                actor=self.carol,
                article=other_article,
                parent=parent,
                body="Cross-article reply.",
            )

    def test_empty_comment_is_rejected(self):
        with self.assertRaises(ValidationError):
            create_comment(
                actor=self.bob,
                article=self.article,
                body="   ",
            )

    def test_unpublished_article_cannot_receive_comments(self):
        self.article.status = Article.Status.DRAFT
        self.article.save(update_fields=["status"])

        with self.assertRaises(PermissionDenied):
            create_comment(
                actor=self.bob,
                article=self.article,
                body="Not allowed.",
            )

    def test_edit_comment_by_author(self):
        comment = create_comment(
            actor=self.bob,
            article=self.article,
            body="Original.",
        )

        edited = edit_comment(
            actor=self.bob,
            comment=comment,
            body="Updated.",
        )

        self.assertEqual(edited.body, "Updated.")
        self.assertIsNotNone(edited.edited_at)

    def test_another_user_cannot_edit_comment(self):
        comment = create_comment(
            actor=self.bob,
            article=self.article,
            body="Original.",
        )

        with self.assertRaises(PermissionDenied):
            edit_comment(
                actor=self.carol,
                comment=comment,
                body="Unauthorized edit.",
            )

    def test_delete_comment_preserves_record_and_redacts_body(self):
        comment = create_comment(
            actor=self.bob,
            article=self.article,
            body="Sensitive original text.",
        )

        deleted = delete_comment(actor=self.bob, comment=comment)

        self.assertEqual(deleted.body, DELETED_COMMENT_TEXT)
        self.assertIsNotNone(deleted.deleted_at)
        self.assertEqual(deleted.deleted_by, self.bob)
        self.assertTrue(Comment.objects.filter(pk=comment.pk).exists())

    def test_another_user_cannot_delete_comment(self):
        comment = create_comment(
            actor=self.bob,
            article=self.article,
            body="Original.",
        )

        with self.assertRaises(PermissionDenied):
            delete_comment(actor=self.carol, comment=comment)

    def test_staff_status_does_not_grant_comment_deletion(self):
        staff = self.create_user("staff")
        staff.is_staff = True
        staff.save(update_fields=["is_staff"])

        comment = create_comment(
            actor=self.bob,
            article=self.article,
            body="Original.",
        )

        with self.assertRaises(PermissionDenied):
            delete_comment(actor=staff, comment=comment)


class ReactionServiceTests(CommunityServiceTestCase):
    def test_add_reaction(self):
        reaction, created = add_reaction(
            actor=self.bob,
            article=self.article,
        )

        self.assertTrue(created)
        self.assertEqual(reaction.user, self.bob)
        self.assertEqual(reaction.reaction_type, Reaction.ReactionType.APPRECIATE)

    def test_reaction_creation_is_idempotent(self):
        first, created_first = add_reaction(
            actor=self.bob,
            article=self.article,
        )
        second, created_second = add_reaction(
            actor=self.bob,
            article=self.article,
        )

        self.assertTrue(created_first)
        self.assertFalse(created_second)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(Reaction.objects.count(), 1)

    def test_unsupported_reaction_is_rejected(self):
        with self.assertRaises(ValidationError):
            add_reaction(
                actor=self.bob,
                article=self.article,
                reaction_type="celebrate",
            )

    def test_remove_own_reaction(self):
        add_reaction(actor=self.bob, article=self.article)

        self.assertTrue(
            remove_reaction(actor=self.bob, article=self.article)
        )
        self.assertFalse(
            remove_reaction(actor=self.bob, article=self.article)
        )

    def test_user_cannot_remove_another_users_reaction(self):
        add_reaction(actor=self.bob, article=self.article)

        self.assertFalse(
            remove_reaction(actor=self.carol, article=self.article)
        )
        self.assertEqual(Reaction.objects.count(), 1)


class FollowServiceTests(CommunityServiceTestCase):
    def test_follow_public_profile(self):
        follow, created = follow_profile(
            actor=self.bob,
            profile=self.alice_profile,
        )

        self.assertTrue(created)
        self.assertEqual(follow.follower, self.bob)
        self.assertEqual(follow.profile, self.alice_profile)
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.alice,
                profile=self.alice_profile,
                event_type=Notification.EventType.PROFILE_FOLLOW,
            ).exists()
        )

    def test_profile_follow_is_idempotent(self):
        first, created_first = follow_profile(
            actor=self.bob,
            profile=self.alice_profile,
        )
        second, created_second = follow_profile(
            actor=self.bob,
            profile=self.alice_profile,
        )

        self.assertTrue(created_first)
        self.assertFalse(created_second)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(Follow.objects.count(), 1)

    def test_cannot_follow_own_profile(self):
        with self.assertRaises(ValidationError):
            follow_profile(
                actor=self.alice,
                profile=self.alice_profile,
            )

    def test_cannot_follow_private_profile(self):
        self.carol.profile.is_public = False
        self.carol.profile.save(update_fields=["is_public"])
    
        with self.assertRaises(PermissionDenied):
            follow_profile(
                actor=self.alice,
                profile=self.carol.profile,
            )

    def test_cannot_follow_inactive_profile(self):
        with self.assertRaises(ValidationError):
            follow_profile(
                actor=self.bob,
                profile=self.inactive_profile,
            )

    def test_follow_organization_notifies_active_managers_once(self):
        organization = self.create_organization(self.alice)

        self.add_organization_member(
            organization,
            self.alice,
            role=Membership.Role.OWNER,
        )
        self.add_organization_member(
            organization,
            self.bob,
            role=Membership.Role.ADMINISTRATOR,
        )
        self.add_organization_member(
            organization,
            self.carol,
            role=Membership.Role.MEMBER,
        )

        follower = self.create_user("organization_follower")

        follow, created = follow_organization(
            actor=follower,
            organization=organization,
        )

        self.assertTrue(created)
        self.assertEqual(follow.organization, organization)

        self.assertEqual(
            Notification.objects.filter(
                event_type=Notification.EventType.ORGANIZATION_FOLLOW,
                organization=organization,
            ).count(),
            2,
        )

        self.assertTrue(
            Notification.objects.filter(
                recipient=self.alice,
                organization=organization,
            ).exists()
        )
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.bob,
                organization=organization,
            ).exists()
        )
        self.assertFalse(
            Notification.objects.filter(
                recipient=self.carol,
                organization=organization,
            ).exists()
        )

    def test_organization_follow_does_not_notify_follower(self):
        organization = self.create_organization(self.alice)
        self.add_organization_member(
            organization,
            self.bob,
            role=Membership.Role.OWNER,
        )

        follow_organization(
            actor=self.bob,
            organization=organization,
        )

        self.assertFalse(
            Notification.objects.filter(
                recipient=self.bob,
                organization=organization,
            ).exists()
        )

    def test_unfollow_is_limited_to_following_user(self):
        follow, _ = follow_profile(
            actor=self.bob,
            profile=self.alice_profile,
        )

        self.assertFalse(unfollow(actor=self.carol, follow=follow))
        self.assertTrue(Follow.objects.filter(pk=follow.pk).exists())

        self.assertTrue(unfollow(actor=self.bob, follow=follow))
        self.assertFalse(Follow.objects.filter(pk=follow.pk).exists())


class BookmarkServiceTests(CommunityServiceTestCase):
    def test_add_article_bookmark(self):
        bookmark, created = add_bookmark(
            actor=self.bob,
            article=self.article,
        )

        self.assertTrue(created)
        self.assertEqual(bookmark.user, self.bob)
        self.assertEqual(bookmark.article, self.article)

    def test_bookmark_creation_is_idempotent(self):
        first, created_first = add_bookmark(
            actor=self.bob,
            article=self.article,
        )
        second, created_second = add_bookmark(
            actor=self.bob,
            article=self.article,
        )

        self.assertTrue(created_first)
        self.assertFalse(created_second)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(Bookmark.objects.count(), 1)

    def test_bookmarks_are_user_specific(self):
        add_bookmark(actor=self.bob, article=self.article)

        self.assertFalse(
            Bookmark.objects.filter(
                user=self.carol,
                article=self.article,
            ).exists()
        )

    def test_remove_own_bookmark(self):
        add_bookmark(actor=self.bob, article=self.article)

        self.assertTrue(
            remove_bookmark(actor=self.bob, article=self.article)
        )
        self.assertFalse(
            remove_bookmark(actor=self.bob, article=self.article)
        )

    def test_unpublished_article_cannot_be_bookmarked(self):
        self.article.status = Article.Status.DRAFT
        self.article.save(update_fields=["status"])

        with self.assertRaises(PermissionDenied):
            add_bookmark(actor=self.bob, article=self.article)


class NotificationServiceTests(CommunityServiceTestCase):
    def setUp(self):
        super().setUp()

        self.notification = Notification.objects.create(
            recipient=self.alice,
            actor=self.bob,
            event_type=Notification.EventType.ARTICLE_PUBLISHED,
            article=self.article,
        )

        self.other_notification = Notification.objects.create(
            recipient=self.bob,
            actor=self.alice,
            event_type=Notification.EventType.PROJECT_PUBLISHED,
            project=self.project,
        )

    def test_user_only_receives_own_notifications(self):
        notifications = get_notifications(actor=self.alice)

        self.assertEqual(
            list(notifications.values_list("pk", flat=True)),
            [self.notification.pk],
        )

    def test_unread_filter(self):
        self.notification.read_at = timezone.now()
        self.notification.save(update_fields=["read_at"])

        unread = get_notifications(
            actor=self.alice,
            unread_only=True,
        )

        self.assertFalse(unread.exists())

    def test_mark_notification_read(self):
        result = mark_notification_read(
            actor=self.alice,
            notification=self.notification,
        )

        self.assertIsNotNone(result.read_at)

    def test_cannot_mark_another_users_notification_read(self):
        with self.assertRaises(PermissionDenied):
            mark_notification_read(
                actor=self.bob,
                notification=self.notification,
            )

    def test_mark_all_notifications_read(self):
        count = mark_all_notifications_read(actor=self.alice)

        self.assertEqual(count, 1)
        self.assertFalse(
            get_notifications(
                actor=self.alice,
                unread_only=True,
            ).exists()
        )


class PublicationNotificationTests(CommunityServiceTestCase):
    def test_article_publication_notifies_followers(self):
        follower = self.create_user("article_follower")
        self.create_profile(follower)

        Follow.objects.create(
            follower=follower,
            profile=self.alice_profile,
        )

        notifications = notify_article_published(
            article=self.article,
            actor=self.alice,
        )

        self.assertEqual(len(notifications), 1)
        self.assertEqual(notifications[0].recipient, follower)
        self.assertEqual(
            notifications[0].event_type,
            Notification.EventType.ARTICLE_PUBLISHED,
        )

    def test_article_publication_excludes_publishing_actor(self):
        Follow.objects.create(
            follower=self.alice,
            profile=self.alice_profile,
        )

        notifications = notify_article_published(
            article=self.article,
            actor=self.alice,
        )

        self.assertEqual(notifications, [])

    def test_unpublished_article_cannot_trigger_publication_notice(self):
        self.article.status = Article.Status.DRAFT
        self.article.save(update_fields=["status"])

        with self.assertRaises(ValidationError):
            notify_article_published(
                article=self.article,
                actor=self.alice,
            )

    def test_public_project_publication_notifies_followers(self):
        follower = self.create_user("project_follower")
        self.create_profile(follower)

        Follow.objects.create(
            follower=follower,
            profile=self.alice_profile,
        )

        notifications = notify_project_published(
            project=self.project,
            actor=self.alice,
        )

        self.assertEqual(len(notifications), 1)
        self.assertEqual(notifications[0].recipient, follower)
        self.assertEqual(
            notifications[0].event_type,
            Notification.EventType.PROJECT_PUBLISHED,
        )

    def test_nonpublic_project_cannot_trigger_publication_notice(self):
        private_project = self.create_project(
            self.alice_profile,
            visibility=Project.Visibility.PRIVATE,
            slug="private-project",
        )

        with self.assertRaises(ValidationError):
            notify_project_published(
                project=private_project,
                actor=self.alice,
            )

    def test_inactive_followers_do_not_receive_publication_notices(self):
        Follow.objects.create(
            follower=self.inactive,
            profile=self.alice_profile,
        )

        notifications = notify_article_published(
            article=self.article,
            actor=self.alice,
        )

        self.assertEqual(notifications, [])
