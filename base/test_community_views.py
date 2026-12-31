from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from base.models import Message, Room, Topic


User = get_user_model()


class CommunityNotebookViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="notebookauthor",
            email="author@example.com",
            password="StrongPassword123!",
            name="Notebook Author",
        )

        self.topic = Topic.objects.create(name="Engineering")

        self.room = Room.objects.create(
            host=self.user,
            topic=self.topic,
            name="Embedded Systems",
            description="Notes on embedded engineering.",
        )

    def test_community_directory_is_public(self):
        response = self.client.get(
            reverse("community"),
            {"q": self.topic.faculty.name},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "base/community.html")
        self.assertContains(response, self.topic.faculty.name)

    def test_community_search_matches_topic(self):
        response = self.client.get(
            reverse("community"),
            {"q": "Engineering"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.topic.faculty.name)

    def test_workspace_remains_authentication_protected(self):
        response = self.client.get(reverse("workspace"))

        self.assertEqual(response.status_code, 302)

    def test_create_notebook_page_renders_existing_form(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("create-room"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "base/room_form.html")

    def test_create_notebook_saves_and_opens_it(self):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("create-room"),
            {
                "faculty": self.topic.faculty.pk,
                "topic_id": self.topic.pk,
                "new_topic": "",
                "name": "Research Notebook",
                "description": "Research notes.",
            },
        )

        room = Room.objects.get(name="Research Notebook")

        self.assertEqual(room.host, self.user)
        self.assertRedirects(
            response,
            reverse("room", kwargs={"pk": room.pk}),
        )

    def test_notebook_detail_is_public(self):
        response = self.client.get(reverse("room", kwargs={"pk": self.room.pk}))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.topic.faculty.name)

    def test_anonymous_user_cannot_comment(self):
        response = self.client.post(
            reverse("room", kwargs={"pk": self.room.pk}),
            {"body": "Anonymous comment."},
        )

        self.assertRedirects(response, reverse("login"))
        self.assertEqual(Message.objects.count(), 0)

    def test_authenticated_user_can_comment(self):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("room", kwargs={"pk": self.room.pk}),
            {"body": "A useful contribution."},
        )

        self.assertRedirects(
            response,
            reverse("room", kwargs={"pk": self.room.pk}),
        )

        self.assertTrue(
            Message.objects.filter(
                room=self.room,
                user=self.user,
                body="A useful contribution.",
            ).exists()
        )

    def test_empty_comment_is_not_saved(self):
        self.client.force_login(self.user)

        self.client.post(
            reverse("room", kwargs={"pk": self.room.pk}),
            {"body": "   "},
        )

        self.assertEqual(Message.objects.count(), 0)

    def test_notebook_owner_can_edit_notebook(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("update-room", kwargs={"pk": self.room.pk}))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "base/room_form.html")

    def test_notebook_owner_can_delete_notebook(self):
        self.client.force_login(self.user)

        response = self.client.post(reverse("delete-room", kwargs={"pk": self.room.pk}))

        self.assertRedirects(response, reverse("community"))
        self.assertFalse(Room.objects.filter(pk=self.room.pk).exists())
