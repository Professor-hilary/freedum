from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from governance.models import GovernanceAssignment
from organizations.models import Organization, OrganizationVerificationEvent

User = get_user_model()

class OrganizationVerificationViewTests(TestCase):

    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="verification_admin",
            email="verification_admin@example.com",
            password="test-password",
        )

        GovernanceAssignment.objects.create(
            user=self.admin,
            role=GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR,
            assigned_by=self.admin,
        )

        self.owner = User.objects.create_user(
            username="verification_owner",
            email="verification_owner@example.com",
            password="test-password",
        )

        self.organization = Organization.objects.create(
            name="Verification Research",
            slug="verification-research",
            created_by=self.owner,
            verification_status=Organization.VerificationStatus.PENDING,
        )

        self.queue_url = reverse(
            "governance:organization_verification",
        )

        self.decision_url = reverse(
            "governance:decide_organization_verification",
            args=[self.organization.pk],
        )

    def test_governance_admin_can_view_pending_queue(self):
        self.client.force_login(self.admin)

        response = self.client.get(self.queue_url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Verification Research")
        self.assertContains(response, "Pending requests")

    def test_unauthorized_user_cannot_view_pending_queue(self):
        self.client.force_login(self.owner)

        response = self.client.get(self.queue_url)

        self.assertEqual(response.status_code, 403)

    def test_non_admin_governance_role_cannot_decide_verification(self):
        auditor = User.objects.create_user(
            username="verification_auditor",
            password="test-password",
        )

        GovernanceAssignment.objects.create(
            user=auditor,
            role=GovernanceAssignment.Role.GOVERNANCE_AUDITOR,
            assigned_by=self.admin,
        )

        self.client.force_login(auditor)

        response = self.client.post(
            self.decision_url,
            {"decision": "verified"},
        )

        self.assertEqual(response.status_code, 403)

        self.organization.refresh_from_db()

        self.assertEqual(
            self.organization.verification_status,
            Organization.VerificationStatus.PENDING,
        )

    def test_governance_admin_can_approve_request(self):
        self.client.force_login(self.admin)

        response = self.client.post(
            self.decision_url,
            {
                "decision": Organization.VerificationStatus.VERIFIED,
                "notes": "Supporting documents reviewed and accepted.",
            },
        )

        self.assertRedirects(response, self.queue_url)

        self.organization.refresh_from_db()

        self.assertEqual(
            self.organization.verification_status,
            Organization.VerificationStatus.VERIFIED,
        )

        event = OrganizationVerificationEvent.objects.get(
            organization=self.organization,
            new_status=Organization.VerificationStatus.VERIFIED,
        )

        self.assertEqual(event.actor, self.admin)
        self.assertEqual(
            event.notes,
            "Supporting documents reviewed and accepted.",
        )

    def test_governance_admin_can_reject_request(self):
        self.client.force_login(self.admin)

        response = self.client.post(
            self.decision_url,
            {
                "decision": Organization.VerificationStatus.REJECTED,
                "notes": "Insufficient supporting documentation.",
            },
        )

        self.assertRedirects(response, self.queue_url)

        self.organization.refresh_from_db()

        self.assertEqual(
            self.organization.verification_status,
            Organization.VerificationStatus.REJECTED,
        )

    def test_get_request_cannot_decide_verification(self):
        self.client.force_login(self.admin)

        response = self.client.get(self.decision_url)

        self.assertEqual(response.status_code, 405)

        self.organization.refresh_from_db()

        self.assertEqual(
            self.organization.verification_status,
            Organization.VerificationStatus.PENDING,
        )
