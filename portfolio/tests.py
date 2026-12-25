from django.contrib.auth.models import AnonymousUser
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from organizations.models import Membership, Organization
from profiles.models import Profile
from taxonomy.models import EditorialDivision
from portfolio.models import ProjectUpdate
from portfolio.services import (
    create_project_update,
    can_view_project_update,
)

from .models import (
    Project,
    ProjectMembership,
    ProjectMilestone,
    ProjectUpdate,
)

from .services import (
    # Keep your existing imports.
    accept_project_invitation,
    can_view_project,
    can_view_project_update,
    can_edit_project,
    can_manage_project,
    cancel_project_milestone,
    complete_project_milestone,
    create_project,
    create_project_milestone,
    create_project_update,
    delete_project_milestone,
    delete_project_update,
    edit_project_milestone,
    edit_project_update,
    invite_project_member,
    reactivate_project_member,
    remove_project_member,
    reopen_project_milestone,
    require_project_view_access,
    require_project_edit_access,
    require_project_management_access,
    require_project_update_view_access,
    publish_project,
    set_project_visibility,
    suspend_project_member,
)


User = get_user_model()


class ProjectCreationServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            username="creator",
            email="creator@example.com",
            password="test-password",
        )

        cls.profile = Profile.objects.create(
            user=cls.user,
            display_name="Project Creator",
        )

        cls.other_user = User.objects.create_user(
            username="outsider",
            email="outsider@example.com",
            password="test-password",
        )
        cls.other_profile = Profile.objects.create(
            user=cls.other_user,
            display_name="Outside Contributor",
        )

        cls.division = EditorialDivision.objects.get(slug="engineering-technology")

        cls.organization = Organization.objects.create(
            name="Test Engineering",
            slug="test-engineering",
            organization_type=Organization.OrganizationType.ENGINEERING_TEAM,
            created_by=cls.user,
        )

    def test_individual_project_is_created_private_with_owner(self):
        project = create_project(
            actor=self.user,
            title="Independent Project",
            slug="independent-project",
            division=self.division,
        )

        self.assertEqual(project.creator, self.profile)
        self.assertIsNone(project.organization)
        self.assertEqual(project.status, Project.Status.PROPOSED)
        self.assertEqual(project.visibility, Project.Visibility.PRIVATE)

        membership = ProjectMembership.objects.get(
            project=project,
            user=self.user,
        )
        self.assertEqual(membership.role, ProjectMembership.Role.OWNER)
        self.assertEqual(membership.status, ProjectMembership.Status.ACTIVE)
        self.assertIsNotNone(membership.joined_at)

    def test_organization_editor_can_create_organizational_project(self):
        Membership.objects.create(
            organization=self.organization,
            user=self.user,
            role=Membership.Role.EDITOR,
            status=Membership.Status.ACTIVE,
        )

        project = create_project(
            actor=self.user,
            title="Organizational Project",
            slug="organizational-project",
            division=self.division,
            organization=self.organization,
        )

        self.assertEqual(project.organization, self.organization)
        self.assertTrue(
            ProjectMembership.objects.filter(
                project=project,
                user=self.user,
                role=ProjectMembership.Role.OWNER,
                status=ProjectMembership.Status.ACTIVE,
            ).exists()
        )

    def test_organization_member_cannot_create_project(self):
        Membership.objects.create(
            organization=self.organization,
            user=self.other_user,
            role=Membership.Role.MEMBER,
            status=Membership.Status.ACTIVE,
        )

        with self.assertRaises(ValidationError):
            create_project(
                actor=self.other_user,
                title="Unauthorized Project",
                slug="unauthorized-project",
                division=self.division,
                organization=self.organization,
            )

        self.assertFalse(Project.objects.filter(slug="unauthorized-project").exists())

    def test_inactive_division_is_rejected(self):
        self.division.is_active = False
        self.division.save(update_fields=["is_active"])

        with self.assertRaises(ValidationError):
            create_project(
                actor=self.user,
                title="Inactive Division Project",
                slug="inactive-division-project",
                division=self.division,
            )

        self.assertFalse(
            Project.objects.filter(slug="inactive-division-project").exists()
        )

    def test_missing_profile_is_rejected(self):
        user_without_profile = User.objects.create_user(
            username="no-profile",
            email="no-profile@example.com",
            password="test-password",
        )

        with self.assertRaises(ValidationError):
            create_project(
                actor=user_without_profile,
                title="Profileless Project",
                slug="profileless-project",
                division=self.division,
            )

        self.assertFalse(Project.objects.filter(slug="profileless-project").exists())

    def test_inactive_actor_is_rejected(self):
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])

        with self.assertRaises(ValidationError):
            create_project(
                actor=self.user,
                title="Inactive Actor Project",
                slug="inactive-actor-project",
                division=self.division,
            )

        self.assertFalse(Project.objects.filter(slug="inactive-actor-project").exists())


class ProjectInvitationServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(
            username="project-owner",
            email="owner@example.com",
            password="test-password",
        )
        cls.owner_profile = Profile.objects.create(
            user=cls.owner,
            display_name="Project Owner",
        )

        cls.manager = User.objects.create_user(
            username="project-manager",
            email="manager@example.com",
            password="test-password",
        )
        cls.manager_profile = Profile.objects.create(
            user=cls.manager,
            display_name="Project Manager",
        )

        cls.editor = User.objects.create_user(
            username="project-editor",
            email="editor@example.com",
            password="test-password",
        )
        cls.editor_profile = Profile.objects.create(
            user=cls.editor,
            display_name="Project Editor",
        )

        cls.viewer = User.objects.create_user(
            username="project-viewer",
            email="viewer@example.com",
            password="test-password",
        )
        cls.viewer_profile = Profile.objects.create(
            user=cls.viewer,
            display_name="Project Viewer",
        )

        cls.target = User.objects.create_user(
            username="project-target",
            email="target@example.com",
            password="test-password",
        )
        cls.target_profile = Profile.objects.create(
            user=cls.target,
            display_name="Invitation Target",
        )

        cls.division = EditorialDivision.objects.get(slug="engineering-technology")

        cls.project = create_project(
            actor=cls.owner,
            title="Invitation Test Project",
            slug="invitation-test-project",
            division=cls.division,
        )

    def setUp(self):
        ProjectMembership.objects.create(
            project=self.project,
            user=self.manager,
            role=ProjectMembership.Role.MANAGER,
            status=ProjectMembership.Status.ACTIVE,
            joined_at=timezone.now(),
        )

        ProjectMembership.objects.create(
            project=self.project,
            user=self.editor,
            role=ProjectMembership.Role.EDITOR,
            status=ProjectMembership.Status.ACTIVE,
            joined_at=timezone.now(),
        )

        ProjectMembership.objects.create(
            project=self.project,
            user=self.viewer,
            role=ProjectMembership.Role.VIEWER,
            status=ProjectMembership.Status.ACTIVE,
            joined_at=timezone.now(),
        )

    def test_owner_can_invite_manager(self):
        membership = invite_project_member(
            project=self.project,
            actor=self.owner,
            user=self.target,
            role=ProjectMembership.Role.MANAGER,
        )

        self.assertEqual(membership.role, ProjectMembership.Role.MANAGER)
        self.assertEqual(membership.status, ProjectMembership.Status.INVITED)
        self.assertEqual(membership.invited_by, self.owner)
        self.assertIsNone(membership.joined_at)

    def test_manager_can_invite_editor(self):
        membership = invite_project_member(
            project=self.project,
            actor=self.manager,
            user=self.target,
            role=ProjectMembership.Role.EDITOR,
        )

        self.assertEqual(membership.role, ProjectMembership.Role.EDITOR)

    def test_manager_cannot_invite_another_manager(self):
        with self.assertRaises(ValidationError):
            invite_project_member(
                project=self.project,
                actor=self.manager,
                user=self.target,
                role=ProjectMembership.Role.MANAGER,
            )

    def test_editor_cannot_invite(self):
        with self.assertRaises(ValidationError):
            invite_project_member(
                project=self.project,
                actor=self.editor,
                user=self.target,
            )

    def test_viewer_cannot_invite(self):
        with self.assertRaises(ValidationError):
            invite_project_member(
                project=self.project,
                actor=self.viewer,
                user=self.target,
            )

    def test_self_invitation_is_rejected(self):
        with self.assertRaises(ValidationError):
            invite_project_member(
                project=self.project,
                actor=self.owner,
                user=self.owner,
            )

    def test_inactive_target_is_rejected(self):
        self.target.is_active = False
        self.target.save(update_fields=["is_active"])

        with self.assertRaises(ValidationError):
            invite_project_member(
                project=self.project,
                actor=self.owner,
                user=self.target,
            )

    def test_existing_membership_cannot_be_duplicated(self):
        with self.assertRaises(ValidationError):
            invite_project_member(
                project=self.project,
                actor=self.owner,
                user=self.manager,
            )

    def test_removed_membership_can_be_reinvited(self):
        membership = ProjectMembership.objects.create(
            project=self.project,
            user=self.target,
            role=ProjectMembership.Role.CONTRIBUTOR,
            status=ProjectMembership.Status.REMOVED,
            removed_at=timezone.now(),
            removed_by=self.owner,
        )

        result = invite_project_member(
            project=self.project,
            actor=self.owner,
            user=self.target,
            role=ProjectMembership.Role.VIEWER,
        )

        self.assertEqual(result.pk, membership.pk)
        self.assertEqual(result.status, ProjectMembership.Status.INVITED)
        self.assertEqual(result.role, ProjectMembership.Role.VIEWER)
        self.assertIsNone(result.removed_at)
        self.assertIsNone(result.removed_by)
        self.assertIsNone(result.joined_at)

    def test_creator_can_invite_manager_after_membership_removal(self):
        creator_membership = ProjectMembership.objects.get(
            project=self.project,
            user=self.owner,
        )
        creator_membership.status = ProjectMembership.Status.REMOVED
        creator_membership.removed_at = timezone.now()
        creator_membership.removed_by = self.owner
        creator_membership.save(update_fields=["status", "removed_at", "removed_by"])

        membership = invite_project_member(
            project=self.project,
            actor=self.owner,
            user=self.target,
            role=ProjectMembership.Role.MANAGER,
        )

        self.assertEqual(membership.role, ProjectMembership.Role.MANAGER)
        self.assertEqual(membership.status, ProjectMembership.Status.INVITED)
        self.assertEqual(membership.invited_by, self.owner)


class ProjectInvitationAcceptanceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(
            username="accept-owner",
            email="accept-owner@example.com",
            password="test-password",
        )
        Profile.objects.create(
            user=cls.owner,
            display_name="Invitation Owner",
        )

        cls.invited_user = User.objects.create_user(
            username="accept-invited",
            email="accept-invited@example.com",
            password="test-password",
        )

        cls.other_user = User.objects.create_user(
            username="accept-other",
            email="accept-other@example.com",
            password="test-password",
        )

        cls.division = EditorialDivision.objects.get(slug="engineering-technology")

        cls.project = create_project(
            actor=cls.owner,
            title="Acceptance Test Project",
            slug="acceptance-test-project",
            division=cls.division,
        )

        cls.invitation = invite_project_member(
            project=cls.project,
            actor=cls.owner,
            user=cls.invited_user,
        )

    def test_invited_user_can_accept_invitation(self):
        membership = accept_project_invitation(
            project=self.project,
            actor=self.invited_user,
        )

        self.assertEqual(membership.pk, self.invitation.pk)
        self.assertEqual(
            membership.status,
            ProjectMembership.Status.ACTIVE,
        )
        self.assertIsNotNone(membership.joined_at)
        self.assertEqual(
            ProjectMembership.objects.filter(
                project=self.project,
                user=self.invited_user,
            ).count(),
            1,
        )

    def test_another_user_cannot_accept_invitation(self):
        with self.assertRaises(ValidationError):
            accept_project_invitation(
                project=self.project,
                actor=self.other_user,
            )

        self.invitation.refresh_from_db()
        self.assertEqual(
            self.invitation.status,
            ProjectMembership.Status.INVITED,
        )

    def test_owner_cannot_accept_another_users_invitation(self):
        with self.assertRaises(ValidationError):
            accept_project_invitation(
                project=self.project,
                actor=self.owner,
            )

    def test_already_accepted_invitation_cannot_be_accepted_again(self):
        accept_project_invitation(
            project=self.project,
            actor=self.invited_user,
        )

        with self.assertRaises(ValidationError):
            accept_project_invitation(
                project=self.project,
                actor=self.invited_user,
            )

    def test_inactive_account_cannot_accept_invitation(self):
        self.invited_user.is_active = False
        self.invited_user.save(update_fields=["is_active"])

        with self.assertRaises(ValidationError):
            accept_project_invitation(
                project=self.project,
                actor=self.invited_user,
            )

        self.invitation.refresh_from_db()
        self.assertEqual(
            self.invitation.status,
            ProjectMembership.Status.INVITED,
        )


class ProjectMembershipSuspensionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(
            username="suspend-owner",
            email="suspend-owner@example.com",
            password="test-password",
        )
        Profile.objects.create(
            user=cls.owner,
            display_name="Suspension Owner",
        )

        cls.manager = User.objects.create_user(
            username="suspend-manager",
            email="suspend-manager@example.com",
            password="test-password",
        )
        Profile.objects.create(
            user=cls.manager,
            display_name="Suspension Manager",
        )

        cls.editor = User.objects.create_user(
            username="suspend-editor",
            email="suspend-editor@example.com",
            password="test-password",
        )
        Profile.objects.create(
            user=cls.editor,
            display_name="Suspension Editor",
        )

        cls.division = EditorialDivision.objects.get(slug="engineering-technology")

        cls.project = create_project(
            actor=cls.owner,
            title="Suspension Test Project",
            slug="suspension-test-project",
            division=cls.division,
        )

    def setUp(self):
        self.manager_membership = ProjectMembership.objects.create(
            project=self.project,
            user=self.manager,
            role=ProjectMembership.Role.MANAGER,
            status=ProjectMembership.Status.ACTIVE,
            joined_at=timezone.now(),
        )

        self.editor_membership = ProjectMembership.objects.create(
            project=self.project,
            user=self.editor,
            role=ProjectMembership.Role.EDITOR,
            status=ProjectMembership.Status.ACTIVE,
            joined_at=timezone.now(),
        )

    def test_owner_can_suspend_manager(self):
        result = suspend_project_member(
            project=self.project,
            actor=self.owner,
            user=self.manager,
        )

        self.assertEqual(result.status, ProjectMembership.Status.SUSPENDED)
        self.assertIsNotNone(result.joined_at)
        self.assertIsNone(result.removed_at)
        self.assertIsNone(result.removed_by)

    def test_manager_can_suspend_editor(self):
        result = suspend_project_member(
            project=self.project,
            actor=self.manager,
            user=self.editor,
        )

        self.assertEqual(result.status, ProjectMembership.Status.SUSPENDED)

    def test_manager_cannot_suspend_owner(self):
        with self.assertRaises(ValidationError):
            suspend_project_member(
                project=self.project,
                actor=self.manager,
                user=self.owner,
            )

    def test_manager_cannot_suspend_another_manager(self):

        another_manager = User.objects.create_user(
            username="removal-manager-two",
            email="removal-manager-two@example.com",
            password="test-password",
        )

        ProjectMembership.objects.create(
            project=self.project,
            user=another_manager,
            role=ProjectMembership.Role.MANAGER,
            status=ProjectMembership.Status.ACTIVE,
            joined_at=timezone.now(),
        )

        with self.assertRaises(ValidationError):
            suspend_project_member(
                project=self.project,
                actor=self.manager,
                user=another_manager,
            )

    def test_member_cannot_suspend_themselves(self):
        with self.assertRaises(ValidationError):
            suspend_project_member(
                project=self.project,
                actor=self.manager,
                user=self.manager,
            )

    def test_last_active_owner_cannot_be_suspended(self):
        with self.assertRaises(ValidationError):
            suspend_project_member(
                project=self.project,
                actor=self.owner,
                user=self.owner,
            )

    def test_non_active_membership_cannot_be_suspended(self):
        self.editor_membership.status = ProjectMembership.Status.SUSPENDED
        self.editor_membership.save(update_fields=["status"])

        with self.assertRaises(ValidationError):
            suspend_project_member(
                project=self.project,
                actor=self.owner,
                user=self.editor,
            )

    def test_editor_cannot_suspend_members(self):
        with self.assertRaises(ValidationError):
            suspend_project_member(
                project=self.project,
                actor=self.editor,
                user=self.manager,
            )

    def test_owner_can_reactivate_suspended_manager(self):
        self.manager_membership.status = ProjectMembership.Status.SUSPENDED
        self.manager_membership.save(update_fields=["status"])

        result = reactivate_project_member(
            project=self.project,
            actor=self.owner,
            user=self.manager,
        )

        self.assertEqual(result.status, ProjectMembership.Status.ACTIVE)

    def test_manager_can_reactivate_suspended_editor(self):
        original_joined_at = self.editor_membership.joined_at

        self.editor_membership.status = ProjectMembership.Status.SUSPENDED
        self.editor_membership.save(update_fields=["status"])

        result = reactivate_project_member(
            project=self.project,
            actor=self.manager,
            user=self.editor,
        )

        self.assertEqual(result.status, ProjectMembership.Status.ACTIVE)
        self.assertEqual(result.joined_at, original_joined_at)

    def test_manager_cannot_reactivate_suspended_manager(self):
        another_manager = User.objects.create_user(
            username="reactivate-manager-two",
            password="test-password",
        )

        ProjectMembership.objects.create(
            project=self.project,
            user=another_manager,
            role=ProjectMembership.Role.MANAGER,
            status=ProjectMembership.Status.SUSPENDED,
            joined_at=timezone.now(),
        )

        with self.assertRaises(ValidationError):
            reactivate_project_member(
                project=self.project,
                actor=self.manager,
                user=another_manager,
            )

    def test_editor_cannot_reactivate_members(self):
        self.editor_membership.status = ProjectMembership.Status.SUSPENDED
        self.editor_membership.save(update_fields=["status"])

        with self.assertRaises(ValidationError):
            reactivate_project_member(
                project=self.project,
                actor=self.editor,
                user=self.editor,
            )

    def test_active_membership_cannot_be_reactivated_again(self):
        with self.assertRaises(ValidationError):
            reactivate_project_member(
                project=self.project,
                actor=self.owner,
                user=self.editor,
            )

    def test_inactive_account_cannot_be_reactivated(self):
        self.editor.is_active = False
        self.editor.save(update_fields=["is_active"])

        self.editor_membership.status = ProjectMembership.Status.SUSPENDED
        self.editor_membership.save(update_fields=["status"])

        with self.assertRaises(ValidationError):
            reactivate_project_member(
                project=self.project,
                actor=self.owner,
                user=self.editor,
            )

    def test_creator_can_suspend_member_after_membership_removal(self):
        creator_membership = ProjectMembership.objects.get(
            project=self.project,
            user=self.owner,
        )
        creator_membership.status = ProjectMembership.Status.REMOVED
        creator_membership.removed_at = timezone.now()
        creator_membership.removed_by = self.owner
        creator_membership.save(update_fields=["status", "removed_at", "removed_by"])

        result = suspend_project_member(
            project=self.project,
            actor=self.owner,
            user=self.editor,
        )

        self.assertEqual(result.status, ProjectMembership.Status.SUSPENDED)


class ProjectMembershipRemovalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(
            username="removal-owner",
            email="removal-owner@example.com",
            password="test-password",
        )
        Profile.objects.create(user=cls.owner, display_name="Removal Owner")

        cls.manager = User.objects.create_user(
            username="removal-manager",
            email="removal-manager@example.com",
            password="test-password",
        )
        Profile.objects.create(user=cls.manager, display_name="Removal Manager")

        cls.member = User.objects.create_user(
            username="removal-member",
            email="removal-member@example.com",
            password="test-password",
        )
        Profile.objects.create(user=cls.member, display_name="Removal Member")

        cls.division = EditorialDivision.objects.get(slug="engineering-technology")

        cls.project = create_project(
            actor=cls.owner,
            title="Removal Test Project",
            slug="removal-test-project",
            division=cls.division,
        )

    def setUp(self):
        self.manager_membership = ProjectMembership.objects.create(
            project=self.project,
            user=self.manager,
            role=ProjectMembership.Role.MANAGER,
            status=ProjectMembership.Status.ACTIVE,
            joined_at=timezone.now(),
        )

        self.member_membership = ProjectMembership.objects.create(
            project=self.project,
            user=self.member,
            role=ProjectMembership.Role.CONTRIBUTOR,
            status=ProjectMembership.Status.ACTIVE,
            joined_at=timezone.now(),
        )

    def test_owner_can_remove_member(self):
        result = remove_project_member(
            project=self.project,
            actor=self.owner,
            user=self.member,
        )

        self.assertEqual(result.status, ProjectMembership.Status.REMOVED)
        self.assertIsNotNone(result.removed_at)
        self.assertEqual(result.removed_by, self.owner)
        self.assertIsNotNone(result.joined_at)

    def test_owner_can_remove_manager(self):
        result = remove_project_member(
            project=self.project,
            actor=self.owner,
            user=self.manager,
        )

        self.assertEqual(result.status, ProjectMembership.Status.REMOVED)

    def test_manager_can_remove_contributor(self):
        result = remove_project_member(
            project=self.project,
            actor=self.manager,
            user=self.member,
        )

        self.assertEqual(result.status, ProjectMembership.Status.REMOVED)

    def test_manager_cannot_remove_owner(self):
        with self.assertRaises(ValidationError):
            remove_project_member(
                project=self.project,
                actor=self.manager,
                user=self.owner,
            )

    def test_manager_cannot_remove_another_manager(self):
        another_manager = User.objects.create_user(
            username="removal-manager-two",
            password="test-password",
        )

        ProjectMembership.objects.create(
            project=self.project,
            user=another_manager,
            role=ProjectMembership.Role.MANAGER,
            status=ProjectMembership.Status.ACTIVE,
            joined_at=timezone.now(),
        )

        with self.assertRaises(ValidationError):
            remove_project_member(
                project=self.project,
                actor=self.manager,
                user=another_manager,
            )

    def test_member_cannot_remove_themselves(self):
        with self.assertRaises(ValidationError):
            remove_project_member(
                project=self.project,
                actor=self.member,
                user=self.member,
            )

    def test_last_active_owner_cannot_be_removed(self):
        with self.assertRaises(ValidationError):
            remove_project_member(
                project=self.project,
                actor=self.owner,
                user=self.owner,
            )

    def test_removed_membership_cannot_be_removed_again(self):
        remove_project_member(
            project=self.project,
            actor=self.owner,
            user=self.member,
        )

        with self.assertRaises(ValidationError):
            remove_project_member(
                project=self.project,
                actor=self.owner,
                user=self.member,
            )

    def test_last_active_owner_cannot_be_removed_by_another_owner(self):
        second_owner = User.objects.create_user(
            username="removal-second-owner",
            email="removal-second-owner@example.com",
            password="test-password",
        )

        ProjectMembership.objects.create(
            project=self.project,
            user=second_owner,
            role=ProjectMembership.Role.OWNER,
            status=ProjectMembership.Status.ACTIVE,
            joined_at=timezone.now(),
        )

        # The second owner removes the original owner.
        remove_project_member(
            project=self.project,
            actor=second_owner,
            user=self.owner,
        )

        # The remaining owner cannot remove themselves.
        # More importantly, no other active owner remains to remove them.
        with self.assertRaises(ValidationError):
            remove_project_member(
                project=self.project,
                actor=self.owner,
                user=second_owner,
            )

    def test_creator_can_remove_member_after_membership_removal(self):
        creator_membership = ProjectMembership.objects.get(
            project=self.project,
            user=self.owner,
        )
        creator_membership.status = ProjectMembership.Status.REMOVED
        creator_membership.removed_at = timezone.now()
        creator_membership.removed_by = self.owner
        creator_membership.save(update_fields=["status", "removed_at", "removed_by"])

        result = remove_project_member(
            project=self.project,
            actor=self.owner,
            user=self.member,
        )

        self.assertEqual(result.status, ProjectMembership.Status.REMOVED)
        self.assertEqual(result.removed_by, self.owner)


class ProjectAccessPolicyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.creator = User.objects.create_user(
            username="access-creator",
            email="access-creator@example.com",
            password="test-password",
        )
        Profile.objects.create(
            user=cls.creator,
            display_name="Access Creator",
        )

        cls.editor = User.objects.create_user(
            username="access-editor",
            email="access-editor@example.com",
            password="test-password",
        )

        cls.contributor = User.objects.create_user(
            username="access-contributor",
            email="access-contributor@example.com",
            password="test-password",
        )

        cls.viewer = User.objects.create_user(
            username="access-viewer",
            email="access-viewer@example.com",
            password="test-password",
        )

        cls.outsider = User.objects.create_user(
            username="access-outsider",
            email="access-outsider@example.com",
            password="test-password",
        )

        cls.division = EditorialDivision.objects.get(slug="engineering-technology")

        cls.project = create_project(
            actor=cls.creator,
            title="Access Control Project",
            slug="access-control-project",
            division=cls.division,
        )

        cls.editor_membership = ProjectMembership.objects.create(
            project=cls.project,
            user=cls.editor,
            role=ProjectMembership.Role.EDITOR,
            status=ProjectMembership.Status.ACTIVE,
            joined_at=timezone.now(),
        )

        cls.contributor_membership = ProjectMembership.objects.create(
            project=cls.project,
            user=cls.contributor,
            role=ProjectMembership.Role.CONTRIBUTOR,
            status=ProjectMembership.Status.ACTIVE,
            joined_at=timezone.now(),
        )

        cls.viewer_membership = ProjectMembership.objects.create(
            project=cls.project,
            user=cls.viewer,
            role=ProjectMembership.Role.VIEWER,
            status=ProjectMembership.Status.ACTIVE,
            joined_at=timezone.now(),
        )

    def test_private_project_is_visible_to_creator(self):
        self.assertTrue(can_view_project(project=self.project, actor=self.creator))

    def test_private_project_is_visible_to_active_members(self):
        self.assertTrue(can_view_project(project=self.project, actor=self.editor))
        self.assertTrue(can_view_project(project=self.project, actor=self.contributor))
        self.assertTrue(can_view_project(project=self.project, actor=self.viewer))

    def test_private_project_is_hidden_from_outsiders(self):
        self.assertFalse(can_view_project(project=self.project, actor=self.outsider))

    def test_private_project_is_hidden_from_anonymous_visitors(self):
        self.assertFalse(
            can_view_project(
                project=self.project,
                actor=AnonymousUser(),
            )
        )

    def test_suspended_member_loses_private_project_access(self):
        self.viewer_membership.status = ProjectMembership.Status.SUSPENDED
        self.viewer_membership.save(update_fields=["status"])

        self.assertFalse(can_view_project(project=self.project, actor=self.viewer))

    def test_removed_member_loses_private_project_access(self):
        self.viewer_membership.status = ProjectMembership.Status.REMOVED
        self.viewer_membership.removed_at = timezone.now()
        self.viewer_membership.removed_by = self.creator
        self.viewer_membership.save(
            update_fields=["status", "removed_at", "removed_by"]
        )

        self.assertFalse(can_view_project(project=self.project, actor=self.viewer))

    def test_invited_member_does_not_receive_access(self):
        invited = User.objects.create_user(
            username="access-invited",
            email="access-invited@example.com",
            password="test-password",
        )

        ProjectMembership.objects.create(
            project=self.project,
            user=invited,
            role=ProjectMembership.Role.CONTRIBUTOR,
            status=ProjectMembership.Status.INVITED,
        )

        self.assertFalse(can_view_project(project=self.project, actor=invited))

    def test_public_project_is_visible_to_anonymous_visitors(self):
        self.project.visibility = Project.Visibility.PUBLIC
        self.project.published_at = timezone.now()
        self.project.published_by = self.creator
        self.project.save(update_fields=["visibility", "published_at", "published_by"])

        self.assertTrue(
            can_view_project(
                project=self.project,
                actor=AnonymousUser(),
            )
        )

    def test_only_editing_roles_can_edit_project(self):
        self.assertTrue(can_edit_project(project=self.project, actor=self.editor))
        self.assertFalse(can_edit_project(project=self.project, actor=self.contributor))
        self.assertFalse(can_edit_project(project=self.project, actor=self.viewer))

    def test_only_management_roles_can_manage_project(self):
        manager = User.objects.create_user(
            username="access-manager",
            email="access-manager@example.com",
            password="test-password",
        )

        ProjectMembership.objects.create(
            project=self.project,
            user=manager,
            role=ProjectMembership.Role.MANAGER,
            status=ProjectMembership.Status.ACTIVE,
            joined_at=timezone.now(),
        )

        self.assertTrue(can_manage_project(project=self.project, actor=manager))
        self.assertFalse(can_manage_project(project=self.project, actor=self.editor))
        self.assertFalse(
            can_manage_project(project=self.project, actor=self.contributor)
        )

    def test_creator_retains_authority_if_membership_is_removed(self):
        creator_membership = ProjectMembership.objects.get(
            project=self.project,
            user=self.creator,
        )

        creator_membership.status = ProjectMembership.Status.REMOVED
        creator_membership.removed_at = timezone.now()
        creator_membership.removed_by = self.creator
        creator_membership.save(update_fields=["status", "removed_at", "removed_by"])

        self.assertTrue(can_view_project(project=self.project, actor=self.creator))
        self.assertTrue(can_edit_project(project=self.project, actor=self.creator))
        self.assertTrue(can_manage_project(project=self.project, actor=self.creator))

    def test_access_requirements_raise_validation_errors(self):
        with self.assertRaises(ValidationError):
            require_project_view_access(
                project=self.project,
                actor=self.outsider,
            )

        with self.assertRaises(ValidationError):
            require_project_edit_access(
                project=self.project,
                actor=self.contributor,
            )

        with self.assertRaises(ValidationError):
            require_project_management_access(
                project=self.project,
                actor=self.editor,
            )


class ProjectPublicationServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.creator = User.objects.create_user(
            username="publication-creator",
            email="publication-creator@example.com",
            password="test-password",
        )
        Profile.objects.create(
            user=cls.creator,
            display_name="Publication Creator",
        )

        cls.manager = User.objects.create_user(
            username="publication-manager",
            email="publication-manager@example.com",
            password="test-password",
        )

        cls.editor = User.objects.create_user(
            username="publication-editor",
            email="publication-editor@example.com",
            password="test-password",
        )

        cls.viewer = User.objects.create_user(
            username="publication-viewer",
            email="publication-viewer@example.com",
            password="test-password",
        )

        cls.outsider = User.objects.create_user(
            username="publication-outsider",
            email="publication-outsider@example.com",
            password="test-password",
        )

        cls.division = EditorialDivision.objects.get(slug="engineering-technology")

        cls.project = create_project(
            actor=cls.creator,
            title="Publication Test Project",
            slug="publication-test-project",
            division=cls.division,
        )

    def setUp(self):
        ProjectMembership.objects.create(
            project=self.project,
            user=self.manager,
            role=ProjectMembership.Role.MANAGER,
            status=ProjectMembership.Status.ACTIVE,
            joined_at=timezone.now(),
        )

        ProjectMembership.objects.create(
            project=self.project,
            user=self.editor,
            role=ProjectMembership.Role.EDITOR,
            status=ProjectMembership.Status.ACTIVE,
            joined_at=timezone.now(),
        )

        ProjectMembership.objects.create(
            project=self.project,
            user=self.viewer,
            role=ProjectMembership.Role.VIEWER,
            status=ProjectMembership.Status.ACTIVE,
            joined_at=timezone.now(),
        )

    def test_creator_can_publish_project(self):
        project = publish_project(
            project=self.project,
            actor=self.creator,
        )

        self.assertEqual(project.visibility, Project.Visibility.PUBLIC)
        self.assertIsNotNone(project.published_at)
        self.assertEqual(project.published_by, self.creator)

    def test_manager_can_publish_project(self):
        project = publish_project(
            project=self.project,
            actor=self.manager,
        )

        self.assertEqual(project.visibility, Project.Visibility.PUBLIC)
        self.assertEqual(project.published_by, self.manager)

    def test_editor_cannot_publish_project(self):
        with self.assertRaises(ValidationError):
            publish_project(
                project=self.project,
                actor=self.editor,
            )

    def test_viewer_cannot_publish_project(self):
        with self.assertRaises(ValidationError):
            publish_project(
                project=self.project,
                actor=self.viewer,
            )

    def test_outsider_cannot_publish_project(self):
        with self.assertRaises(ValidationError):
            publish_project(
                project=self.project,
                actor=self.outsider,
            )

    def test_anonymous_user_cannot_publish_project(self):
        with self.assertRaises(ValidationError):
            publish_project(
                project=self.project,
                actor=AnonymousUser(),
            )

    def test_inactive_division_prevents_publication(self):
        self.division.is_active = False
        self.division.save(update_fields=["is_active"])

        with self.assertRaises(ValidationError):
            publish_project(
                project=self.project,
                actor=self.creator,
            )

        self.project.refresh_from_db()
        self.assertEqual(
            self.project.visibility,
            Project.Visibility.PRIVATE,
        )
        self.assertIsNone(self.project.published_at)
        self.assertIsNone(self.project.published_by)

    def test_already_public_project_cannot_be_published_again(self):
        publish_project(
            project=self.project,
            actor=self.creator,
        )

        with self.assertRaises(ValidationError):
            publish_project(
                project=self.project,
                actor=self.creator,
            )

    def test_published_project_can_be_withdrawn_to_private(self):
        publish_project(
            project=self.project,
            actor=self.creator,
        )

        project = set_project_visibility(
            project=self.project,
            actor=self.creator,
            visibility=Project.Visibility.PRIVATE,
        )

        self.assertEqual(project.visibility, Project.Visibility.PRIVATE)
        self.assertIsNone(project.published_at)
        self.assertIsNone(project.published_by)

    def test_published_project_can_become_organization_only(self):
        organization = Organization.objects.create(
            name="Publication Organization",
            slug="publication-organization",
            organization_type=Organization.OrganizationType.ENGINEERING_TEAM,
            created_by=self.creator,
        )

        Membership.objects.create(
            organization=organization,
            user=self.creator,
            role=Membership.Role.OWNER,
            status=Membership.Status.ACTIVE,
        )

        self.project.organization = organization
        self.project.save(update_fields=["organization"])

        publish_project(
            project=self.project,
            actor=self.creator,
        )

        project = set_project_visibility(
            project=self.project,
            actor=self.creator,
            visibility=Project.Visibility.ORGANIZATION,
        )

        self.assertEqual(
            project.visibility,
            Project.Visibility.ORGANIZATION,
        )
        self.assertIsNone(project.published_at)
        self.assertIsNone(project.published_by)

    def test_organization_visibility_requires_organization(self):
        with self.assertRaises(ValidationError):
            set_project_visibility(
                project=self.project,
                actor=self.creator,
                visibility=Project.Visibility.ORGANIZATION,
            )

        self.project.refresh_from_db()
        self.assertEqual(
            self.project.visibility,
            Project.Visibility.PRIVATE,
        )

    def test_direct_public_visibility_change_is_rejected(self):
        with self.assertRaises(ValidationError):
            set_project_visibility(
                project=self.project,
                actor=self.creator,
                visibility=Project.Visibility.PUBLIC,
            )

        self.project.refresh_from_db()
        self.assertEqual(
            self.project.visibility,
            Project.Visibility.PRIVATE,
        )

    def test_completed_project_can_be_published(self):
        self.project.status = Project.Status.COMPLETED
        self.project.save(update_fields=["status"])

        project = publish_project(
            project=self.project,
            actor=self.creator,
        )

        self.assertEqual(project.status, Project.Status.COMPLETED)
        self.assertEqual(project.visibility, Project.Visibility.PUBLIC)

    def test_same_non_public_visibility_is_idempotent(self):
        project = set_project_visibility(
            project=self.project,
            actor=self.creator,
            visibility=Project.Visibility.PRIVATE,
        )

        self.assertEqual(project.visibility, Project.Visibility.PRIVATE)

    def test_unauthorized_user_cannot_change_visibility(self):
        with self.assertRaises(ValidationError):
            set_project_visibility(
                project=self.project,
                actor=self.outsider,
                visibility=Project.Visibility.PRIVATE,
            )

    def test_withdrawing_project_demotes_public_updates(self):
        publish_project(
            project=self.project,
            actor=self.creator,
        )

        update = create_project_update(
            project=self.project,
            actor=self.creator,
            title="Public progress update",
            body="The project has reached an important milestone.",
            visibility=ProjectUpdate.Visibility.PUBLIC,
        )

        set_project_visibility(
            project=self.project,
            actor=self.creator,
            visibility=Project.Visibility.PRIVATE,
        )

        update.refresh_from_db()

        self.assertEqual(
            update.visibility,
            ProjectUpdate.Visibility.PROJECT,
        )

    def test_withdrawn_project_updates_are_no_longer_public(self):
        publish_project(
            project=self.project,
            actor=self.creator,
        )

        update = create_project_update(
            project=self.project,
            actor=self.creator,
            title="Public progress update",
            body="The project has reached an important milestone.",
            visibility=ProjectUpdate.Visibility.PUBLIC,
        )

        set_project_visibility(
            project=self.project,
            actor=self.creator,
            visibility=Project.Visibility.PRIVATE,
        )

        update.refresh_from_db()

        self.assertFalse(
            can_view_project_update(
                update=update,
                actor=AnonymousUser(),
            )
        )

        self.assertTrue(
            can_view_project_update(
                update=update,
                actor=self.viewer,
            )
        )

    def test_republishing_project_does_not_republish_old_updates(self):
        publish_project(
            project=self.project,
            actor=self.creator,
        )

        update = create_project_update(
            project=self.project,
            actor=self.creator,
            title="Earlier public update",
            body="An update published before withdrawal.",
            visibility=ProjectUpdate.Visibility.PUBLIC,
        )

        set_project_visibility(
            project=self.project,
            actor=self.creator,
            visibility=Project.Visibility.PRIVATE,
        )

        publish_project(
            project=self.project,
            actor=self.creator,
        )

        self.project.refresh_from_db()
        update.refresh_from_db()

        self.assertEqual(
            self.project.visibility,
            Project.Visibility.PUBLIC,
        )
        self.assertEqual(
            update.visibility,
            ProjectUpdate.Visibility.PROJECT,
        )


class ProjectUpdateServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.creator = User.objects.create_user(
            username="update_creator",
            email="update_creator@example.com",
            password="test-password",
        )
        cls.manager = User.objects.create_user(
            username="update_manager",
            email="update_manager@example.com",
            password="test-password",
        )
        cls.editor = User.objects.create_user(
            username="update_editor",
            email="update_editor@example.com",
            password="test-password",
        )
        cls.contributor = User.objects.create_user(
            username="update_contributor",
            email="update_contributor@example.com",
            password="test-password",
        )
        cls.viewer = User.objects.create_user(
            username="update_viewer",
            email="update_viewer@example.com",
            password="test-password",
        )
        cls.outsider = User.objects.create_user(
            username="update_outsider",
            email="update_outsider@example.com",
            password="test-password",
        )

        for user in [
            cls.creator,
            cls.manager,
            cls.editor,
            cls.contributor,
            cls.viewer,
            cls.outsider,
        ]:
            Profile.objects.create(
                user=user,
                display_name=user.username,
            )

        cls.division = EditorialDivision.objects.get(slug="engineering-technology")

    def setUp(self):
        self.project = create_project(
            actor=self.creator,
            title="Update Test Project",
            slug="update-test-project",
            division=self.division,
        )

        for user, role in [
            (self.manager, ProjectMembership.Role.MANAGER),
            (self.editor, ProjectMembership.Role.EDITOR),
            (self.contributor, ProjectMembership.Role.CONTRIBUTOR),
            (self.viewer, ProjectMembership.Role.VIEWER),
        ]:
            ProjectMembership.objects.create(
                project=self.project,
                user=user,
                role=role,
                status=ProjectMembership.Status.ACTIVE,
                joined_at=timezone.now(),
            )

    def test_contributor_can_create_project_update(self):
        update = create_project_update(
            project=self.project,
            actor=self.contributor,
            title="Development progress",
            body="The prototype is progressing.",
        )

        self.assertEqual(update.author.user, self.contributor)
        self.assertEqual(
            update.visibility,
            ProjectUpdate.Visibility.PROJECT,
        )

    def test_editor_can_create_project_update(self):
        update = create_project_update(
            project=self.project,
            actor=self.editor,
            title="Engineering update",
            body="Design work is underway.",
        )

        self.assertEqual(update.author.user, self.editor)

    def test_viewer_cannot_create_project_update(self):
        with self.assertRaises(ValidationError):
            create_project_update(
                project=self.project,
                actor=self.viewer,
                title="Unauthorized update",
                body="This should fail.",
            )

    def test_outsider_cannot_create_project_update(self):
        with self.assertRaises(ValidationError):
            create_project_update(
                project=self.project,
                actor=self.outsider,
                title="Unauthorized update",
                body="This should fail.",
            )

    def test_public_update_requires_public_project(self):
        with self.assertRaises(ValidationError):
            create_project_update(
                project=self.project,
                actor=self.editor,
                title="Public update",
                body="This should fail.",
                visibility=ProjectUpdate.Visibility.PUBLIC,
            )

    def test_editor_can_create_public_update_on_public_project(self):
        publish_project(
            project=self.project,
            actor=self.creator,
        )

        update = create_project_update(
            project=self.project,
            actor=self.editor,
            title="Public progress",
            body="The project is now public.",
            visibility=ProjectUpdate.Visibility.PUBLIC,
        )

        self.assertEqual(
            update.visibility,
            ProjectUpdate.Visibility.PUBLIC,
        )

    def test_contributor_cannot_create_public_update(self):
        publish_project(
            project=self.project,
            actor=self.creator,
        )

        with self.assertRaises(ValidationError):
            create_project_update(
                project=self.project,
                actor=self.contributor,
                title="Public update",
                body="This should fail.",
                visibility=ProjectUpdate.Visibility.PUBLIC,
            )

    def test_update_author_can_edit_own_update(self):
        update = create_project_update(
            project=self.project,
            actor=self.contributor,
            title="Original title",
            body="Original body",
        )

        edited = edit_project_update(
            update=update,
            actor=self.contributor,
            title="Revised title",
            body="Revised body",
            visibility=ProjectUpdate.Visibility.PROJECT,
        )

        self.assertEqual(edited.title, "Revised title")
        self.assertEqual(edited.body, "Revised body")

    def test_manager_can_edit_another_members_update(self):
        update = create_project_update(
            project=self.project,
            actor=self.contributor,
            title="Original title",
            body="Original body",
        )

        edited = edit_project_update(
            update=update,
            actor=self.manager,
            title="Manager revision",
            body="Updated information",
            visibility=ProjectUpdate.Visibility.PROJECT,
        )

        self.assertEqual(edited.title, "Manager revision")

    def test_unrelated_viewer_cannot_edit_update(self):
        update = create_project_update(
            project=self.project,
            actor=self.contributor,
            title="Original title",
            body="Original body",
        )

        with self.assertRaises(ValidationError):
            edit_project_update(
                update=update,
                actor=self.viewer,
                title="Unauthorized edit",
                body="This should fail.",
                visibility=ProjectUpdate.Visibility.PROJECT,
            )

    def test_author_can_edit_own_update_after_membership_removal(self):
        update = create_project_update(
            project=self.project,
            actor=self.contributor,
            title="Original title",
            body="Original body",
        )

        membership = ProjectMembership.objects.get(
            project=self.project,
            user=self.contributor,
        )
        membership.status = ProjectMembership.Status.REMOVED
        membership.removed_at = timezone.now()
        membership.removed_by = self.creator
        membership.save()

        edited = edit_project_update(
            update=update,
            actor=self.contributor,
            title="Author revision",
            body="The author retains ownership of their contribution.",
            visibility=ProjectUpdate.Visibility.PROJECT,
        )

        self.assertEqual(edited.title, "Author revision")

    def test_public_update_cannot_be_created_on_private_project(self):
        with self.assertRaises(ValidationError):
            create_project_update(
                project=self.project,
                actor=self.creator,
                title="Public update",
                body="Invalid visibility.",
                visibility=ProjectUpdate.Visibility.PUBLIC,
            )

    def test_public_update_is_visible_to_anonymous_users(self):
        publish_project(
            project=self.project,
            actor=self.creator,
        )

        update = create_project_update(
            project=self.project,
            actor=self.editor,
            title="Public announcement",
            body="Visible to everyone.",
            visibility=ProjectUpdate.Visibility.PUBLIC,
        )

        self.assertTrue(
            can_view_project_update(
                update=update,
                actor=AnonymousUser(),
            )
        )

    def test_project_only_update_is_not_visible_to_anonymous_users(self):
        update = create_project_update(
            project=self.project,
            actor=self.contributor,
            title="Internal update",
            body="Members only.",
        )

        self.assertFalse(
            can_view_project_update(
                update=update,
                actor=AnonymousUser(),
            )
        )

    def test_viewer_can_read_project_only_update(self):
        update = create_project_update(
            project=self.project,
            actor=self.contributor,
            title="Member update",
            body="For project members.",
        )

        self.assertTrue(
            can_view_project_update(
                update=update,
                actor=self.viewer,
            )
        )

    def test_outsider_cannot_read_project_only_update(self):
        update = create_project_update(
            project=self.project,
            actor=self.contributor,
            title="Member update",
            body="For project members.",
        )

        self.assertFalse(
            can_view_project_update(
                update=update,
                actor=self.outsider,
            )
        )

    def test_view_access_requirement_rejects_unauthorized_user(self):
        update = create_project_update(
            project=self.project,
            actor=self.contributor,
            title="Member update",
            body="For project members.",
        )

        with self.assertRaises(ValidationError):
            require_project_update_view_access(
                update=update,
                actor=self.outsider,
            )

    def test_manager_can_delete_project_update(self):
        update = create_project_update(
            project=self.project,
            actor=self.contributor,
            title="Temporary update",
            body="To be removed.",
        )

        delete_project_update(
            update=update,
            actor=self.manager,
        )

        self.assertFalse(ProjectUpdate.objects.filter(pk=update.pk).exists())

    def test_contributor_cannot_delete_project_update(self):
        update = create_project_update(
            project=self.project,
            actor=self.contributor,
            title="Protected update",
            body="This should remain.",
        )

        with self.assertRaises(ValidationError):
            delete_project_update(
                update=update,
                actor=self.contributor,
            )

        self.assertTrue(ProjectUpdate.objects.filter(pk=update.pk).exists())


class ProjectMilestoneServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.creator = User.objects.create_user(
            username="milestone_creator",
            email="milestone_creator@example.com",
            password="test-password",
        )
        cls.manager = User.objects.create_user(
            username="milestone_manager",
            email="milestone_manager@example.com",
            password="test-password",
        )
        cls.editor = User.objects.create_user(
            username="milestone_editor",
            email="milestone_editor@example.com",
            password="test-password",
        )
        cls.viewer = User.objects.create_user(
            username="milestone_viewer",
            email="milestone_viewer@example.com",
            password="test-password",
        )
        cls.outsider = User.objects.create_user(
            username="milestone_outsider",
            email="milestone_outsider@example.com",
            password="test-password",
        )

        for user in [
            cls.creator,
            cls.manager,
            cls.editor,
            cls.viewer,
            cls.outsider,
        ]:
            Profile.objects.create(
                user=user,
                display_name=user.username,
            )

        cls.division = EditorialDivision.objects.get(slug="engineering-technology")

    def setUp(self):
        self.project = create_project(
            actor=self.creator,
            title="Milestone Test Project",
            slug="milestone-test-project",
            division=self.division,
        )

        for user, role in [
            (self.manager, ProjectMembership.Role.MANAGER),
            (self.editor, ProjectMembership.Role.EDITOR),
            (self.viewer, ProjectMembership.Role.VIEWER),
        ]:
            ProjectMembership.objects.create(
                project=self.project,
                user=user,
                role=role,
                status=ProjectMembership.Status.ACTIVE,
                joined_at=timezone.now(),
            )

    def create_milestone(self, actor=None):
        return create_project_milestone(
            project=self.project,
            actor=actor or self.creator,
            title="Build prototype",
            description="Complete the first working prototype.",
        )

    def test_creator_can_create_milestone(self):
        milestone = self.create_milestone()

        self.assertEqual(milestone.created_by.user, self.creator)
        self.assertEqual(
            milestone.status,
            ProjectMilestone.Status.PENDING,
        )

    def test_editor_can_create_milestone(self):
        milestone = self.create_milestone(actor=self.editor)

        self.assertEqual(milestone.created_by.user, self.editor)

    def test_viewer_cannot_create_milestone(self):
        with self.assertRaises(ValidationError):
            self.create_milestone(actor=self.viewer)

    def test_outsider_cannot_create_milestone(self):
        with self.assertRaises(ValidationError):
            self.create_milestone(actor=self.outsider)

    def test_editor_can_edit_milestone(self):
        milestone = self.create_milestone()

        edited = edit_project_milestone(
            milestone=milestone,
            actor=self.editor,
            title="Revised milestone",
            description="Updated description.",
            due_date=None,
        )

        self.assertEqual(edited.title, "Revised milestone")

    def test_viewer_cannot_edit_milestone(self):
        milestone = self.create_milestone()

        with self.assertRaises(ValidationError):
            edit_project_milestone(
                milestone=milestone,
                actor=self.viewer,
                title="Unauthorized edit",
                description="Should fail.",
                due_date=None,
            )

    def test_editor_can_complete_milestone(self):
        milestone = self.create_milestone(actor=self.editor)

        completed = complete_project_milestone(
            milestone=milestone,
            actor=self.editor,
        )

        self.assertEqual(
            completed.status,
            ProjectMilestone.Status.COMPLETED,
        )
        self.assertIsNotNone(completed.completed_at)
        self.assertEqual(completed.completed_by, self.editor)

    def test_completion_records_authenticated_actor(self):
        milestone = self.create_milestone()

        completed = complete_project_milestone(
            milestone=milestone,
            actor=self.editor,
        )

        self.assertEqual(completed.completed_by_id, self.editor.pk)

    def test_completed_milestone_cannot_be_completed_again(self):
        milestone = self.create_milestone()

        complete_project_milestone(
            milestone=milestone,
            actor=self.creator,
        )

        with self.assertRaises(ValidationError):
            complete_project_milestone(
                milestone=milestone,
                actor=self.creator,
            )

    def test_completed_milestone_can_be_reopened(self):
        milestone = self.create_milestone()

        complete_project_milestone(
            milestone=milestone,
            actor=self.creator,
        )

        reopened = reopen_project_milestone(
            milestone=milestone,
            actor=self.creator,
        )

        self.assertEqual(
            reopened.status,
            ProjectMilestone.Status.PENDING,
        )
        self.assertIsNone(reopened.completed_at)
        self.assertIsNone(reopened.completed_by)

    def test_completed_milestone_can_be_reopened_as_in_progress(self):
        milestone = self.create_milestone()

        complete_project_milestone(
            milestone=milestone,
            actor=self.creator,
        )

        reopened = reopen_project_milestone(
            milestone=milestone,
            actor=self.creator,
            status=ProjectMilestone.Status.IN_PROGRESS,
        )

        self.assertEqual(
            reopened.status,
            ProjectMilestone.Status.IN_PROGRESS,
        )
        self.assertIsNone(reopened.completed_at)
        self.assertIsNone(reopened.completed_by)

    def test_non_completed_milestone_cannot_be_reopened(self):
        milestone = self.create_milestone()

        with self.assertRaises(ValidationError):
            reopen_project_milestone(
                milestone=milestone,
                actor=self.creator,
            )

    def test_completed_milestone_cannot_be_edited(self):
        milestone = self.create_milestone()

        complete_project_milestone(
            milestone=milestone,
            actor=self.creator,
        )

        with self.assertRaises(ValidationError):
            edit_project_milestone(
                milestone=milestone,
                actor=self.creator,
                title="Changed after completion",
                description="Should fail.",
                due_date=None,
            )

    def test_manager_can_cancel_pending_milestone(self):
        milestone = self.create_milestone()

        cancelled = cancel_project_milestone(
            milestone=milestone,
            actor=self.manager,
        )

        self.assertEqual(
            cancelled.status,
            ProjectMilestone.Status.CANCELLED,
        )
        self.assertIsNone(cancelled.completed_at)
        self.assertIsNone(cancelled.completed_by)

    def test_editor_cannot_cancel_milestone(self):
        milestone = self.create_milestone()

        with self.assertRaises(ValidationError):
            cancel_project_milestone(
                milestone=milestone,
                actor=self.editor,
            )

    def test_completed_milestone_cannot_be_cancelled(self):
        milestone = self.create_milestone()

        complete_project_milestone(
            milestone=milestone,
            actor=self.creator,
        )

        with self.assertRaises(ValidationError):
            cancel_project_milestone(
                milestone=milestone,
                actor=self.manager,
            )

    def test_manager_can_delete_milestone(self):
        milestone = self.create_milestone()

        delete_project_milestone(
            milestone=milestone,
            actor=self.manager,
        )

        self.assertFalse(ProjectMilestone.objects.filter(pk=milestone.pk).exists())

    def test_editor_cannot_delete_milestone(self):
        milestone = self.create_milestone()

        with self.assertRaises(ValidationError):
            delete_project_milestone(
                milestone=milestone,
                actor=self.editor,
            )

        self.assertTrue(ProjectMilestone.objects.filter(pk=milestone.pk).exists())
