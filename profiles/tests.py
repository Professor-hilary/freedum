from django.db import IntegrityError, transaction
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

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
