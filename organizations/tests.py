from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone
from unittest.mock import patch
from governance.models import GovernanceAssignment

from .services import (
    activate_membership,
    change_membership_role,
    create_organization,
    decide_organization_verification,
    invite_member,
    remove_membership,
    request_organization_verification,
    suspend_membership,
    transfer_ownership,
    update_organization_profile,
)
from .models import (
    Membership,
    Organization,
    OrganizationVerificationEvent,
)


User = get_user_model()


class OrganizationModelTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="founder",
            email="founder@example.com",
            password="TestPassword123!",
        )

    def test_organization_records_creator(self):
        organization = Organization.objects.create(
            name="Freedum Research",
            slug="freedum-research",
            created_by=self.user,
        )

        self.assertEqual(organization.created_by, self.user)

    def test_organization_is_unverified_by_default(self):
        organization = Organization.objects.create(
            name="Freedum Research",
            slug="freedum-research",
            created_by=self.user,
        )

        self.assertEqual(
            organization.verification_status,
            Organization.VerificationStatus.UNVERIFIED,
        )

    def test_organization_type_defaults_to_other(self):
        organization = Organization.objects.create(
            name="Freedum Research",
            slug="freedum-research",
            created_by=self.user,
        )

        self.assertEqual(
            organization.organization_type,
            Organization.OrganizationType.OTHER,
        )

    def test_organization_slug_is_unique(self):
        Organization.objects.create(
            name="First Organization",
            slug="freedum",
            created_by=self.user,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Organization.objects.create(
                    name="Second Organization",
                    slug="freedum",
                    created_by=self.user,
                )

    def test_creator_cannot_be_deleted_while_organization_exists(self):
        Organization.objects.create(
            name="Freedum Research",
            slug="freedum-research",
            created_by=self.user,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.user.delete()


class MembershipModelTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="member",
            email="member@example.com",
            password="TestPassword123!",
        )

        self.organization = Organization.objects.create(
            name="Freedum Research",
            slug="freedum-research",
            created_by=self.user,
        )

    def test_membership_belongs_to_organization_and_user(self):
        membership = Membership.objects.create(
            organization=self.organization,
            user=self.user,
        )

        self.assertEqual(membership.organization, self.organization)
        self.assertEqual(membership.user, self.user)

    def test_membership_defaults_to_member_role(self):
        membership = Membership.objects.create(
            organization=self.organization,
            user=self.user,
        )

        self.assertEqual(
            membership.role,
            Membership.Role.MEMBER,
        )

    def test_membership_defaults_to_pending_status(self):
        membership = Membership.objects.create(
            organization=self.organization,
            user=self.user,
        )

        self.assertEqual(
            membership.status,
            Membership.Status.PENDING,
        )

    def test_membership_has_no_joined_date_before_activation(self):
        membership = Membership.objects.create(
            organization=self.organization,
            user=self.user,
        )

        self.assertIsNone(membership.joined_at)

    def test_user_cannot_join_same_organization_twice(self):
        Membership.objects.create(
            organization=self.organization,
            user=self.user,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Membership.objects.create(
                    organization=self.organization,
                    user=self.user,
                )

    def test_deleting_organization_deletes_its_memberships(self):
        Membership.objects.create(
            organization=self.organization,
            user=self.user,
        )

        self.organization.delete()

        self.assertFalse(
            Membership.objects.filter(
                organization_id=self.organization.pk,
            ).exists()
        )


class OrganizationServiceTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="founder",
            email="founder@example.com",
            password="TestPassword123!",
        )

    def test_creation_assigns_creator_as_active_owner(self):
        organization = create_organization(
            created_by=self.user,
            name="Freedum Research",
            slug="freedum-research",
        )

        membership = Membership.objects.get(
            organization=organization,
            user=self.user,
        )

        self.assertEqual(
            organization.created_by,
            self.user,
        )
        self.assertEqual(membership.role, Membership.Role.OWNER)
        self.assertEqual(membership.status, Membership.Status.ACTIVE)
        self.assertIsNotNone(membership.joined_at)

    def test_creation_preserves_supplied_organization_details(self):
        organization = create_organization(
            created_by=self.user,
            name="Freedum Engineering",
            slug="freedum-engineering",
            organization_type=Organization.OrganizationType.ENGINEERING_TEAM,
            description="Engineering and innovation.",
            website="https://example.com",
            location="Kampala, Uganda",
        )

        self.assertEqual(
            organization.organization_type,
            Organization.OrganizationType.ENGINEERING_TEAM,
        )
        self.assertEqual(
            organization.description,
            "Engineering and innovation.",
        )
        self.assertEqual(organization.website, "https://example.com")
        self.assertEqual(organization.location, "Kampala, Uganda")

    def test_membership_failure_rolls_back_organization_creation(self):
        with patch(
            "organizations.services.Membership.objects.create",
            side_effect=RuntimeError("Simulated membership failure"),
        ):
            with self.assertRaises(RuntimeError):
                create_organization(
                    created_by=self.user,
                    name="Failed Organization",
                    slug="failed-organization",
                )

        self.assertFalse(
            Organization.objects.filter(
                slug="failed-organization",
            ).exists()
        )


class MembershipServiceTests(TestCase):

    def setUp(self):
        self.owner = User.objects.create_user(
            username="owner",
            email="owner@example.com",
            password="TestPassword123!",
        )

        self.member = User.objects.create_user(
            username="member",
            email="member@example.com",
            password="TestPassword123!",
        )

        self.organization = create_organization(
            created_by=self.owner,
            name="Freedum Research",
            slug="freedum-research",
        )

    def test_owner_can_invite_member(self):
        membership = invite_member(
            organization=self.organization,
            actor=self.owner,
            user=self.member,
        )

        self.assertEqual(membership.role, Membership.Role.MEMBER)
        self.assertEqual(membership.status, Membership.Status.PENDING)
        self.assertIsNone(membership.joined_at)

    def test_unauthorized_user_cannot_invite_member(self):
        with self.assertRaises(PermissionError):
            invite_member(
                organization=self.organization,
                actor=self.member,
                user=User.objects.create_user(
                    username="another",
                    email="another@example.com",
                    password="TestPassword123!",
                ),
            )

        self.assertEqual(
            Membership.objects.filter(
                organization=self.organization,
            ).count(),
            1,
        )

    def test_invitation_cannot_assign_owner_role(self):
        membership = invite_member(
            organization=self.organization,
            actor=self.owner,
            user=self.member,
        )

        self.assertNotEqual(membership.role, Membership.Role.OWNER)

    def test_owner_can_activate_pending_membership(self):
        invite_member(
            organization=self.organization,
            actor=self.owner,
            user=self.member,
        )

        membership = activate_membership(
            organization=self.organization,
            actor=self.owner,
            user=self.member,
        )

        self.assertEqual(membership.status, Membership.Status.ACTIVE)
        self.assertIsNotNone(membership.joined_at)

    def test_cannot_activate_already_active_membership(self):
        with self.assertRaises(ValueError):
            activate_membership(
                organization=self.organization,
                actor=self.owner,
                user=self.owner,
            )

    def test_unauthorized_user_cannot_activate_membership(self):
        invite_member(
            organization=self.organization,
            actor=self.owner,
            user=self.member,
        )

        with self.assertRaises(PermissionError):
            activate_membership(
                organization=self.organization,
                actor=self.member,
                user=self.member,
            )

        membership = Membership.objects.get(
            organization=self.organization,
            user=self.member,
        )

        self.assertEqual(membership.status, Membership.Status.PENDING)
        self.assertIsNone(membership.joined_at)

    def test_owner_can_suspend_active_member(self):
        invite_member(
            organization=self.organization,
            actor=self.owner,
            user=self.member,
        )

        activate_membership(
            organization=self.organization,
            actor=self.owner,
            user=self.member,
        )

        membership = suspend_membership(
            organization=self.organization,
            actor=self.owner,
            user=self.member,
        )

        self.assertEqual(
            membership.status,
            Membership.Status.SUSPENDED,
        )

    def test_cannot_suspend_pending_membership(self):
        invite_member(
            organization=self.organization,
            actor=self.owner,
            user=self.member,
        )

        with self.assertRaises(ValueError):
            suspend_membership(
                organization=self.organization,
                actor=self.owner,
                user=self.member,
            )

    def test_cannot_suspend_last_active_owner(self):
        with self.assertRaises(ValueError):
            suspend_membership(
                organization=self.organization,
                actor=self.owner,
                user=self.owner,
            )

        membership = Membership.objects.get(
            organization=self.organization,
            user=self.owner,
        )

        self.assertEqual(membership.status, Membership.Status.ACTIVE)

    def test_administrator_cannot_suspend_owner(self):
        administrator = User.objects.create_user(
            username="administrator",
            email="administrator@example.com",
            password="TestPassword123!",
        )

        co_owner = User.objects.create_user(
            username="coowner",
            email="coowner@example.com",
            password="TestPassword123!",
        )

        Membership.objects.create(
            organization=self.organization,
            user=administrator,
            role=Membership.Role.ADMINISTRATOR,
            status=Membership.Status.ACTIVE,
            joined_at=timezone.now(),
        )

        Membership.objects.create(
            organization=self.organization,
            user=co_owner,
            role=Membership.Role.OWNER,
            status=Membership.Status.ACTIVE,
            joined_at=timezone.now(),
        )

        with self.assertRaises(PermissionError):
            suspend_membership(
                organization=self.organization,
                actor=administrator,
                user=self.owner,
            )

        self.assertTrue(
            Membership.objects.filter(
                organization=self.organization,
                user=self.owner,
                role=Membership.Role.OWNER,
                status=Membership.Status.ACTIVE,
            ).exists()
        )

    def test_owner_can_promote_member_to_editor(self):
        invite_member(
            organization=self.organization,
            actor=self.owner,
            user=self.member,
        )

        activate_membership(
            organization=self.organization,
            actor=self.owner,
            user=self.member,
        )

        membership = change_membership_role(
            organization=self.organization,
            actor=self.owner,
            user=self.member,
            new_role=Membership.Role.EDITOR,
        )

        self.assertEqual(membership.role, Membership.Role.EDITOR)

    def test_administrator_cannot_promote_member(self):
        administrator = User.objects.create_user(
            username="administrator",
            email="administrator@example.com",
            password="TestPassword123!",
        )

        Membership.objects.create(
            organization=self.organization,
            user=administrator,
            role=Membership.Role.ADMINISTRATOR,
            status=Membership.Status.ACTIVE,
            joined_at=timezone.now(),
        )

        invite_member(
            organization=self.organization,
            actor=self.owner,
            user=self.member,
        )

        activate_membership(
            organization=self.organization,
            actor=self.owner,
            user=self.member,
        )

        with self.assertRaises(PermissionError):
            change_membership_role(
                organization=self.organization,
                actor=administrator,
                user=self.member,
                new_role=Membership.Role.EDITOR,
            )

    def test_cannot_change_owner_role_directly(self):
        with self.assertRaises(ValueError):
            change_membership_role(
                organization=self.organization,
                actor=self.owner,
                user=self.owner,
                new_role=Membership.Role.MEMBER,
            )

    def test_cannot_assign_owner_role_through_role_change(self):
        invite_member(
            organization=self.organization,
            actor=self.owner,
            user=self.member,
        )

        activate_membership(
            organization=self.organization,
            actor=self.owner,
            user=self.member,
        )

        with self.assertRaises(ValueError):
            change_membership_role(
                organization=self.organization,
                actor=self.owner,
                user=self.member,
                new_role=Membership.Role.OWNER,
            )

    def test_owner_can_transfer_ownership(self):
        invite_member(
            organization=self.organization,
            actor=self.owner,
            user=self.member,
        )

        activate_membership(
            organization=self.organization,
            actor=self.owner,
            user=self.member,
        )

        new_owner_membership = transfer_ownership(
            organization=self.organization,
            actor=self.owner,
            new_owner=self.member,
        )

        old_owner_membership = Membership.objects.get(
            organization=self.organization,
            user=self.owner,
        )

        self.assertEqual(
            new_owner_membership.role,
            Membership.Role.OWNER,
        )
        self.assertEqual(
            old_owner_membership.role,
            Membership.Role.ADMINISTRATOR,
        )

    def test_ownership_transfer_preserves_original_creator(self):
        invite_member(
            organization=self.organization,
            actor=self.owner,
            user=self.member,
        )

        activate_membership(
            organization=self.organization,
            actor=self.owner,
            user=self.member,
        )

        transfer_ownership(
            organization=self.organization,
            actor=self.owner,
            new_owner=self.member,
        )

        self.organization.refresh_from_db()

        self.assertEqual(self.organization.created_by, self.owner)

    def test_cannot_transfer_ownership_to_pending_member(self):
        invite_member(
            organization=self.organization,
            actor=self.owner,
            user=self.member,
        )

        with self.assertRaises(ValueError):
            transfer_ownership(
                organization=self.organization,
                actor=self.owner,
                new_owner=self.member,
            )

    def test_non_owner_cannot_transfer_ownership(self):
        with self.assertRaises(Membership.DoesNotExist):
            transfer_ownership(
                organization=self.organization,
                actor=self.member,
                new_owner=self.owner,
            )

    def test_cannot_transfer_ownership_to_self(self):
        with self.assertRaises(ValueError):
            transfer_ownership(
                organization=self.organization,
                actor=self.owner,
                new_owner=self.owner,
            )

    def test_owner_can_remove_member(self):
        invite_member(
            organization=self.organization,
            actor=self.owner,
            user=self.member,
        )

        remove_membership(
            organization=self.organization,
            actor=self.owner,
            user=self.member,
        )

        membership = Membership.objects.get(
            organization=self.organization,
            user=self.member,
        )

        self.assertEqual(membership.status, Membership.Status.REMOVED)
        self.assertEqual(membership.removed_by, self.owner)
        self.assertIsNotNone(membership.removed_at)

    def test_cannot_remove_owner_directly(self):
        with self.assertRaises(ValueError):
            remove_membership(
                organization=self.organization,
                actor=self.owner,
                user=self.owner,
            )

    def test_cannot_remove_own_membership(self):
        with self.assertRaises(ValueError):
            remove_membership(
                organization=self.organization,
                actor=self.owner,
                user=self.owner,
            )

    def test_administrator_cannot_remove_another_administrator(self):
        administrator = User.objects.create_user(
            username="administrator",
            email="administrator@example.com",
            password="TestPassword123!",
        )

        another_admin = User.objects.create_user(
            username="anotheradmin",
            email="anotheradmin@example.com",
            password="TestPassword123!",
        )

        Membership.objects.create(
            organization=self.organization,
            user=administrator,
            role=Membership.Role.ADMINISTRATOR,
            status=Membership.Status.ACTIVE,
            joined_at=timezone.now(),
        )

        Membership.objects.create(
            organization=self.organization,
            user=another_admin,
            role=Membership.Role.ADMINISTRATOR,
            status=Membership.Status.ACTIVE,
            joined_at=timezone.now(),
        )

        with self.assertRaises(PermissionError):
            remove_membership(
                organization=self.organization,
                actor=administrator,
                user=another_admin,
            )

    def test_administrator_can_remove_ordinary_member(self):
        administrator = User.objects.create_user(
            username="administrator",
            email="administrator@example.com",
            password="TestPassword123!",
        )

        Membership.objects.create(
            organization=self.organization,
            user=administrator,
            role=Membership.Role.ADMINISTRATOR,
            status=Membership.Status.ACTIVE,
            joined_at=timezone.now(),
        )

        invite_member(
            organization=self.organization,
            actor=self.owner,
            user=self.member,
        )

        remove_membership(
            organization=self.organization,
            actor=administrator,
            user=self.member,
        )

        membership = Membership.objects.get(
            organization=self.organization,
            user=self.member,
        )

        self.assertEqual(membership.status, Membership.Status.REMOVED)
        self.assertEqual(membership.removed_by, administrator)
        self.assertIsNotNone(membership.removed_at)

    def test_owner_cannot_suspend_own_membership(self):
        co_owner = User.objects.create_user(
            username="coowner",
            email="coowner@example.com",
            password="TestPassword123!",
        )

        Membership.objects.create(
            organization=self.organization,
            user=co_owner,
            role=Membership.Role.OWNER,
            status=Membership.Status.ACTIVE,
            joined_at=timezone.now(),
        )

        with self.assertRaises(ValueError):
            suspend_membership(
                organization=self.organization,
                actor=self.owner,
                user=self.owner,
            )

        membership = Membership.objects.get(
            organization=self.organization,
            user=self.owner,
        )

        self.assertEqual(membership.status, Membership.Status.ACTIVE)

    def test_ownership_transfer_to_self_is_rejected(self):
        with self.assertRaises(ValueError):
            transfer_ownership(
                organization=self.organization,
                actor=self.owner,
                new_owner=self.owner,
            )

    def test_removed_member_can_be_invited_again(self):
        original = invite_member(
            organization=self.organization,
            actor=self.owner,
            user=self.member,
        )

        remove_membership(
            organization=self.organization,
            actor=self.owner,
            user=self.member,
        )

        reinvited = invite_member(
            organization=self.organization,
            actor=self.owner,
            user=self.member,
        )

        self.assertEqual(reinvited.pk, original.pk)
        self.assertEqual(reinvited.role, Membership.Role.MEMBER)
        self.assertEqual(reinvited.status, Membership.Status.PENDING)
        self.assertIsNone(reinvited.joined_at)
        self.assertIsNone(reinvited.removed_at)
        self.assertIsNone(reinvited.removed_by)


class OrganizationGovernanceServiceTests(TestCase):

    def setUp(self):
        self.owner = User.objects.create_user(
            username="governance_owner",
            email="governance_owner@example.com",
            password="TestPassword123!",
        )

        self.member = User.objects.create_user(
            username="governance_member",
            email="governance_member@example.com",
            password="TestPassword123!",
        )

        self.admin = User.objects.create_superuser(
            username="platform_admin",
            email="platform_admin@example.com",
            password="TestPassword123!",
        )

        GovernanceAssignment.objects.create(
            user=self.admin,
            role=GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR,
            assigned_by=self.admin,
        )

        self.organization = create_organization(
            created_by=self.owner,
            name="Governance Research",
            slug="governance-research",
        )

    def test_owner_can_update_organization_profile(self):
        organization = update_organization_profile(
            organization=self.organization,
            actor=self.owner,
            name="Governance Engineering",
            description="Research and engineering.",
            location="Kampala, Uganda",
        )

        self.assertEqual(
            organization.name,
            "Governance Engineering",
        )
        self.assertEqual(
            organization.description,
            "Research and engineering.",
        )
        self.assertEqual(
            organization.location,
            "Kampala, Uganda",
        )

    def test_ordinary_member_cannot_update_organization_profile(self):
        invite_member(
            organization=self.organization,
            actor=self.owner,
            user=self.member,
        )

        with self.assertRaises(PermissionError):
            update_organization_profile(
                organization=self.organization,
                actor=self.member,
                name="Unauthorized Change",
            )

        self.organization.refresh_from_db()
        self.assertEqual(
            self.organization.name,
            "Governance Research",
        )

    def test_profile_update_rejects_governance_fields(self):
        with self.assertRaises(ValueError):
            update_organization_profile(
                organization=self.organization,
                actor=self.owner,
                verification_status=(Organization.VerificationStatus.VERIFIED),
            )

        self.organization.refresh_from_db()
        self.assertEqual(
            self.organization.verification_status,
            Organization.VerificationStatus.UNVERIFIED,
        )

    def test_owner_can_request_verification(self):
        event = request_organization_verification(
            organization=self.organization,
            actor=self.owner,
            notes="Submitting organizational documents.",
        )

        self.organization.refresh_from_db()

        self.assertEqual(
            self.organization.verification_status,
            Organization.VerificationStatus.PENDING,
        )
        self.assertEqual(event.actor, self.owner)
        self.assertEqual(
            event.previous_status,
            Organization.VerificationStatus.UNVERIFIED,
        )
        self.assertEqual(
            event.new_status,
            Organization.VerificationStatus.PENDING,
        )

    def test_unauthorized_member_cannot_request_verification(self):
        with self.assertRaises(PermissionError):
            request_organization_verification(
                organization=self.organization,
                actor=self.member,
            )

        self.organization.refresh_from_db()
        self.assertEqual(
            self.organization.verification_status,
            Organization.VerificationStatus.UNVERIFIED,
        )

    def test_verified_organization_cannot_request_verification_again(self):
        request_organization_verification(
            organization=self.organization,
            actor=self.owner,
        )

        decide_organization_verification(
            organization=self.organization,
            actor=self.admin,
            decision=Organization.VerificationStatus.VERIFIED,
        )

        with self.assertRaises(ValueError):
            request_organization_verification(
                organization=self.organization,
                actor=self.owner,
            )

    def test_platform_admin_can_verify_organization(self):
        request_organization_verification(
            organization=self.organization,
            actor=self.owner,
        )

        event = decide_organization_verification(
            organization=self.organization,
            actor=self.admin,
            decision=Organization.VerificationStatus.VERIFIED,
            notes="Documents reviewed and approved.",
        )

        self.organization.refresh_from_db()

        self.assertEqual(
            self.organization.verification_status,
            Organization.VerificationStatus.VERIFIED,
        )
        self.assertEqual(event.actor, self.admin)
        self.assertEqual(
            event.previous_status,
            Organization.VerificationStatus.PENDING,
        )
        self.assertEqual(
            event.new_status,
            Organization.VerificationStatus.VERIFIED,
        )

    def test_platform_admin_can_reject_verification(self):
        request_organization_verification(
            organization=self.organization,
            actor=self.owner,
        )

        event = decide_organization_verification(
            organization=self.organization,
            actor=self.admin,
            decision=Organization.VerificationStatus.REJECTED,
            notes="Insufficient supporting documentation.",
        )

        self.organization.refresh_from_db()

        self.assertEqual(
            self.organization.verification_status,
            Organization.VerificationStatus.REJECTED,
        )
        self.assertEqual(
            event.new_status,
            Organization.VerificationStatus.REJECTED,
        )

    def test_staff_without_superuser_authority_cannot_verify(self):
        staff_user = User.objects.create_user(
            username="ordinary_staff",
            email="ordinary_staff@example.com",
            password="TestPassword123!",
            is_staff=True,
        )

        request_organization_verification(
            organization=self.organization,
            actor=self.owner,
        )

        with self.assertRaises(PermissionError):
            decide_organization_verification(
                organization=self.organization,
                actor=staff_user,
                decision=Organization.VerificationStatus.VERIFIED,
            )

        self.organization.refresh_from_db()
        self.assertEqual(
            self.organization.verification_status,
            Organization.VerificationStatus.PENDING,
        )

    def test_only_pending_requests_can_receive_decisions(self):
        with self.assertRaises(ValueError):
            decide_organization_verification(
                organization=self.organization,
                actor=self.admin,
                decision=Organization.VerificationStatus.VERIFIED,
            )

    def test_invalid_verification_decision_is_rejected(self):
        with self.assertRaises(ValueError):
            decide_organization_verification(
                organization=self.organization,
                actor=self.admin,
                decision=Organization.VerificationStatus.PENDING,
            )

    def test_rejected_organization_can_request_verification_again(self):
        request_organization_verification(
            organization=self.organization,
            actor=self.owner,
        )

        decide_organization_verification(
            organization=self.organization,
            actor=self.admin,
            decision=Organization.VerificationStatus.REJECTED,
        )

        event = request_organization_verification(
            organization=self.organization,
            actor=self.owner,
            notes="Additional documents supplied.",
        )

        self.organization.refresh_from_db()

        self.assertEqual(
            self.organization.verification_status,
            Organization.VerificationStatus.PENDING,
        )
        self.assertEqual(
            event.previous_status,
            Organization.VerificationStatus.REJECTED,
        )

    def test_verification_history_is_preserved(self):
        request_organization_verification(
            organization=self.organization,
            actor=self.owner,
        )

        decide_organization_verification(
            organization=self.organization,
            actor=self.admin,
            decision=Organization.VerificationStatus.REJECTED,
        )

        events = OrganizationVerificationEvent.objects.filter(
            organization=self.organization,
        ).order_by("created_at")

        self.assertEqual(events.count(), 2)


class OrganizationViewTests(TestCase):

    def setUp(self):
        self.owner = User.objects.create_user(
            username="viewowner",
            email="viewowner@example.com",
            password="TestPassword123!",
        )

        self.member = User.objects.create_user(
            username="viewmember",
            email="viewmember@example.com",
            password="TestPassword123!",
        )

        self.organization = create_organization(
            created_by=self.owner,
            name="Freedum Engineering",
            slug="freedum-engineering",
            organization_type=Organization.OrganizationType.ENGINEERING_TEAM,
            description="Engineering and innovation.",
        )

    def test_organization_directory_only_shows_public_organizations(self):
        response = self.client.get("/organizations/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No public organizations found.")
        self.assertNotContains(response, "Freedum Engineering")

    def test_public_organization_appears_in_directory(self):
        self.organization.is_public = True
        self.organization.save(update_fields=["is_public"])

        response = self.client.get("/organizations/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Freedum Engineering")

    def test_private_organization_public_page_returns_404(self):
        response = self.client.get(
            "/organizations/freedum-engineering/"
        )

        self.assertEqual(response.status_code, 404)

    def test_public_organization_page_is_accessible(self):
        self.organization.is_public = True
        self.organization.save(update_fields=["is_public"])

        response = self.client.get(
            "/organizations/freedum-engineering/"
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Freedum Engineering")
        self.assertNotContains(response, "Membership management")

    def test_anonymous_user_cannot_access_organization_workspace(self):
        response = self.client.get(
            "/organizations/freedum-engineering/workspace/"
        )

        self.assertEqual(response.status_code, 302)

    def test_active_owner_can_access_workspace(self):
        self.client.force_login(self.owner)

        response = self.client.get(
            "/organizations/freedum-engineering/workspace/"
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Membership management")

    def test_nonmember_cannot_access_private_workspace(self):
        self.client.force_login(self.member)

        response = self.client.get(
            "/organizations/freedum-engineering/workspace/"
        )

        self.assertEqual(response.status_code, 404)

    def test_owner_can_make_organization_public(self):
        self.client.force_login(self.owner)

        response = self.client.post(
            "/organizations/freedum-engineering/update/",
            {
                "name": "Freedum Engineering",
                "organization_type": Organization.OrganizationType.ENGINEERING_TEAM,
                "description": "Engineering and innovation.",
                "website": "",
                "location": "Kampala",
                "is_public": "on",
            },
        )

        self.assertEqual(response.status_code, 302)

        self.organization.refresh_from_db()
        self.assertTrue(self.organization.is_public)

    def test_owner_can_invite_existing_freedum_user(self):
        self.client.force_login(self.owner)

        response = self.client.post(
            "/organizations/freedum-engineering/invite/",
            {"email": self.member.email},
        )

        self.assertEqual(response.status_code, 302)

        membership = Membership.objects.get(
            organization=self.organization,
            user=self.member,
        )

        self.assertEqual(membership.status, Membership.Status.PENDING)

    def test_organization_creation_creates_owner_membership(self):
        self.client.force_login(self.member)

        response = self.client.post(
            "/organizations/create/",
            {
                "name": "New Research Group",
                "slug": "new-research-group",
                "organization_type": Organization.OrganizationType.RESEARCH_INSTITUTION,
                "description": "Research and development.",
                "website": "",
                "location": "Kampala",
            },
        )

        self.assertEqual(response.status_code, 302)

        organization = Organization.objects.get(
            slug="new-research-group"
        )

        membership = Membership.objects.get(
            organization=organization,
            user=self.member,
        )

        self.assertEqual(membership.role, Membership.Role.OWNER)
        self.assertEqual(membership.status, Membership.Status.ACTIVE)

    def test_non_manager_cannot_change_organization_profile(self):
        Membership.objects.create(
            organization=self.organization,
            user=self.member,
            role=Membership.Role.EDITOR,
            status=Membership.Status.ACTIVE,
            joined_at=timezone.now(),
        )

        self.client.force_login(self.member)

        response = self.client.post(
            "/organizations/freedum-engineering/update/",
            {
                "name": "Unauthorized Change",
                "organization_type": Organization.OrganizationType.OTHER,
                "description": "",
                "website": "",
                "location": "",
            },
        )

        self.assertEqual(response.status_code, 404)

        self.organization.refresh_from_db()
        self.assertEqual(
            self.organization.name,
            "Freedum Engineering",
        )
