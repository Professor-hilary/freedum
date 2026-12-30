from datetime import datetime, timedelta
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.test import TestCase, override_settings
from django.urls import reverse
from django.conf import settings
from django.core import mail
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from profiles.models import Profile
from unittest.mock import patch
import re


User = get_user_model()


class AuthenticationViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="existingcontributor",
            email="contributor@example.com",
            password="StrongPassword123!",
        )
        Profile.objects.create(
            user=self.user,
            display_name="Existing Contributor",
        )

    def test_login_page_uses_public_template(self):
        response = self.client.get(reverse("login"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "base/login.html")
        self.assertTemplateUsed(response, "public/base.html")

    def test_login_accepts_email_and_password(self):
        response = self.client.post(
            reverse("login"),
            {
                "email": "contributor@example.com",
                "password": "StrongPassword123!",
            },
        )

        self.assertRedirects(response, reverse("workspace"))
        self.assertTrue(int(self.client.session["_auth_user_id"]) == self.user.pk)

    def test_login_normalizes_email(self):
        response = self.client.post(
            reverse("login"),
            {
                "email": "  CONTRIBUTOR@EXAMPLE.COM  ",
                "password": "StrongPassword123!",
            },
        )

        self.assertRedirects(response, reverse("workspace"))
        self.assertTrue(self.client.session.get("_auth_user_id"))

    def test_invalid_login_shows_generic_error(self):
        response = self.client.post(
            reverse("login"),
            {
                "email": "unknown@example.com",
                "password": "WrongPassword123!",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Email or password is incorrect.")
        self.assertNotContains(response, "User doesn't exist")

    def test_login_rejects_external_next_url(self):
        response = self.client.post(
            reverse("login"),
            {
                "email": "contributor@example.com",
                "password": "StrongPassword123!",
                "next": "https://example.com/",
            },
        )

        self.assertRedirects(response, reverse("workspace"))

    def test_registration_creates_user_and_private_profile(self):
        response = self.client.post(
            reverse("register"),
            {
                "username": "NewContributor",
                "email": "NEW@example.com",
                "display_name": "New Contributor",
                "password1": "StrongPassword123!",
                "password2": "StrongPassword123!",
            },
        )

        self.assertRedirects(response, reverse("workspace"))

        user = User.objects.get(username="newcontributor")
        profile = Profile.objects.get(user=user)

        self.assertEqual(user.email, "new@example.com")
        self.assertEqual(user.name, "New Contributor")
        self.assertEqual(profile.display_name, "New Contributor")
        self.assertFalse(profile.is_public)
        self.assertTrue(self.client.session.get("_auth_user_id"))

    def test_registration_defaults_display_name_to_username(self):
        response = self.client.post(
            reverse("register"),
            {
                "username": "ContributorTwo",
                "email": "two@example.com",
                "password1": "StrongPassword123!",
                "password2": "StrongPassword123!",
            },
        )

        self.assertRedirects(response, reverse("workspace"))

        user = User.objects.get(username="contributortwo")
        profile = Profile.objects.get(user=user)

        self.assertEqual(user.name, "contributortwo")
        self.assertEqual(profile.display_name, user.name)

    def test_invalid_registration_does_not_create_account(self):
        response = self.client.post(
            reverse("register"),
            {
                "username": "InvalidContributor",
                "email": "invalid@example.com",
                "password1": "short",
                "password2": "different",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="invalidcontributor").exists())
        self.assertFalse(
            Profile.objects.filter(user__email="invalid@example.com").exists()
        )

    def test_logout_requires_post(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("logout"))

        self.assertEqual(response.status_code, 405)
        self.assertTrue(self.client.session.get("_auth_user_id"))

    def test_logout_post_ends_session(self):
        self.client.force_login(self.user)

        response = self.client.post(reverse("logout"))

        self.assertRedirects(response, reverse("home"))
        self.assertFalse(self.client.session.get("_auth_user_id"))

    def test_long_username_does_not_overflow_legacy_name_field(self):
        username = "contributor" + ("x" * 50)

        response = self.client.post(
            reverse("register"),
            {
                "username": username,
                "email": "longname@example.com",
                "password1": "StrongPassword123!",
                "password2": "StrongPassword123!",
            },
        )

        self.assertRedirects(response, reverse("workspace"))

        user = User.objects.get(username=username.lower())
        self.assertEqual(len(user.name), 50)
        self.assertEqual(user.name, username.lower()[:50])


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    DEFAULT_FROM_EMAIL="accounts@freedum.test",
)
class PasswordRecoveryTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="recoveryuser",
            email="recovery@example.com",
            password="OriginalPassword123!",
        )

    def request_reset(self, email=None):
        return self.client.post(
            reverse("password_reset"),
            {"email": email or self.user.email},
        )

    def get_reset_path(self):
        self.assertEqual(len(mail.outbox), 1)

        email_body = mail.outbox[0].body

        match = re.search(
            r"http://testserver(?P<path>/reset/\S+)",
            email_body,
        )

        self.assertIsNotNone(match)

        return match.group("path")

    def test_reset_request_page_renders(self):
        response = self.client.get(reverse("password_reset"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "base/password_reset_form.html",
        )

    def test_valid_email_sends_reset_instructions(self):
        response = self.request_reset()

        self.assertRedirects(
            response,
            reverse("password_reset_done"),
        )

        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            mail.outbox[0].to,
            [self.user.email],
        )
        self.assertIn("Reset your Freedum password", mail.outbox[0].subject)

    def test_unknown_email_returns_same_confirmation_page(self):
        response = self.request_reset("unknown@example.com")

        self.assertRedirects(
            response,
            reverse("password_reset_done"),
        )

        self.assertEqual(len(mail.outbox), 0)

    def test_reset_email_contains_valid_link(self):
        self.request_reset()

        reset_path = self.get_reset_path()

        response = self.client.get(reset_path)

        self.assertEqual(response.status_code, 302)
        self.assertIn("/reset/", response.url)
        self.assertIn("set-password", response.url)

    def test_user_can_change_password_using_reset_link(self):
        self.request_reset()

        reset_path = self.get_reset_path()

        response = self.client.get(reset_path)
        confirm_url = response.url

        response = self.client.post(
            confirm_url,
            {
                "new_password1": "ReplacementPassword456!",
                "new_password2": "ReplacementPassword456!",
            },
        )

        self.assertRedirects(
            response,
            reverse("password_reset_complete"),
        )

        self.user.refresh_from_db()

        self.assertTrue(self.user.check_password("ReplacementPassword456!"))
        self.assertFalse(self.client.session.get("_auth_user_id"))

    def test_reset_link_cannot_be_reused(self):
        self.request_reset()

        reset_path = self.get_reset_path()

        response = self.client.get(reset_path)
        confirm_url = response.url

        self.client.post(
            confirm_url,
            {
                "new_password1": "ReplacementPassword456!",
                "new_password2": "ReplacementPassword456!",
            },
        )

        response = self.client.get(reset_path)

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "Reset link unavailable",
        )

    def test_invalid_token_is_rejected(self):
        uid = urlsafe_base64_encode(force_bytes(self.user.pk))

        response = self.client.get(
            reverse(
                "password_reset_confirm",
                kwargs={
                    "uidb64": uid,
                    "token": "invalid-token",
                },
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "Reset link unavailable",
        )

    def test_expired_token_is_rejected(self):
        token = default_token_generator.make_token(self.user)

        uid = urlsafe_base64_encode(force_bytes(self.user.pk))

        reset_path = reverse(
            "password_reset_confirm",
            kwargs={
                "uidb64": uid,
                "token": token,
            },
        )

        future = (
            timezone.now() + timedelta(seconds=settings.PASSWORD_RESET_TIMEOUT + 10)
        ).replace(tzinfo=None)

        with patch.object(
            default_token_generator,
            "_now",
            return_value=future,
        ):
            response = self.client.get(reset_path)

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "Reset link unavailable",
        )

    def test_password_mismatch_does_not_change_password(self):
        self.request_reset()

        reset_path = self.get_reset_path()

        response = self.client.get(reset_path)

        response = self.client.post(
            response.url,
            {
                "new_password1": "ReplacementPassword456!",
                "new_password2": "DifferentPassword789!",
            },
        )

        self.assertEqual(response.status_code, 200)

        self.user.refresh_from_db()

        self.assertTrue(self.user.check_password("OriginalPassword123!"))

    def test_weak_password_is_rejected(self):
        self.request_reset()

        reset_path = self.get_reset_path()

        response = self.client.get(reset_path)

        response = self.client.post(
            response.url,
            {
                "new_password1": "123",
                "new_password2": "123",
            },
        )

        self.assertEqual(response.status_code, 200)

        self.user.refresh_from_db()

        self.assertTrue(self.user.check_password("OriginalPassword123!"))
