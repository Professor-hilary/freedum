from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from base.models import Message, Room, Topic
from taxonomy.models import NotebookFaculty


User = get_user_model()


class NotebookLibraryTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="notebookauthor",
            email="notebook@example.com",
            password="StrongPassword123!",
            name="Notebook Author",
        )

        self.faculty = NotebookFaculty.objects.get(
            slug="computer-science"
        )

        self.other_faculty = NotebookFaculty.objects.get(
            slug="accounting-and-finance"
        )

        self.topic = Topic.objects.create(
            faculty=self.faculty,
            name="C++",
        )

        self.room = Room.objects.create(
            host=self.user,
            topic=self.topic,
            name="C++ Move Semantics",
            description="An explanation of move semantics.",
        )

    def test_community_displays_faculty_directory(self):
        response = self.client.get(reverse("community"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "base/community.html")
        self.assertContains(response, self.faculty.name)
        self.assertContains(response, "Knowledge library")

    def test_community_search_finds_faculty_through_subject(self):
        response = self.client.get(
            reverse("community"),
            {"q": "C++"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.faculty.name)

    def test_faculty_page_displays_its_subjects(self):
        response = self.client.get(
            reverse(
                "faculty-detail",
                kwargs={"slug": self.faculty.slug},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "C++")
        self.assertContains(response, "C++ Move Semantics")

    def test_subject_page_displays_its_notebooks(self):
        response = self.client.get(
            reverse(
                "topic-detail",
                kwargs={"pk": self.topic.pk},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "C++ Move Semantics")

    def test_notebook_creation_creates_subject_within_selected_faculty(self):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("create-room"),
            {
                "faculty": self.other_faculty.pk,
                "topic_id": "",
                "new_topic": "Financial Reporting",
                "name": "Understanding Financial Statements",
                "description": "A practical introduction.",
            },
        )

        self.assertEqual(response.status_code, 302)

        topic = Topic.objects.get(
            faculty=self.other_faculty,
            name="Financial Reporting",
        )

        room = Room.objects.get(
            name="Understanding Financial Statements"
        )

        self.assertEqual(room.topic, topic)
        self.assertEqual(room.host, self.user)

    def test_notebook_creation_rejects_subject_from_another_faculty(self):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("create-room"),
            {
                "faculty": self.other_faculty.pk,
                "topic_id": self.topic.pk,
                "new_topic": "",
                "name": "Invalid faculty notebook",
                "description": "This should not be created.",
            },
        )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(
            Room.objects.filter(name="Invalid faculty notebook").exists()
        )

    def test_existing_subject_can_be_used_for_new_notebook(self):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("create-room"),
            {
                "faculty": self.faculty.pk,
                "topic_id": self.topic.pk,
                "new_topic": "",
                "name": "C++ Templates",
                "description": "An introduction to templates.",
            },
        )

        self.assertEqual(response.status_code, 302)

        room = Room.objects.get(name="C++ Templates")
        self.assertEqual(room.topic, self.topic)

    def test_notebook_comments_remain_attached_to_the_page(self):
        Message.objects.create(
            user=self.user,
            room=self.room,
            body="A useful contribution.",
        )

        response = self.client.get(
            reverse("room", kwargs={"pk": self.room.pk})
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "A useful contribution.")

    def test_notebook_edit_preserves_existing_subject(self):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("update-room", kwargs={"pk": self.room.pk}),
            {
                "faculty": self.faculty.pk,
                "topic_id": self.topic.pk,
                "new_topic": "",
                "name": "Updated C++ Move Semantics",
                "description": "Updated content.",
            },
        )

        self.assertEqual(response.status_code, 302)

        self.room.refresh_from_db()

        self.assertEqual(self.room.topic, self.topic)
        self.assertEqual(self.room.name, "Updated C++ Move Semantics")

    def test_non_owner_cannot_edit_notebook(self):
        other_user = User.objects.create_user(
            username="anotherauthor",
            email="another@example.com",
            password="StrongPassword123!",
        )

        self.client.force_login(other_user)

        response = self.client.get(
            reverse("update-room", kwargs={"pk": self.room.pk})
        )

        self.assertEqual(response.status_code, 403)
