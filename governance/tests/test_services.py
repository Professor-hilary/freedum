from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase

from taxonomy.models import EditorialDivision

from governance.models import (
    ConflictOfInterest,
    GovernanceAssignment,
    GovernanceAuditEvent,
    GovernanceDecision,
    GovernancePolicyVersion,
    Scope,
)
from governance.services import (
    adopt_policy_version,
    assess_conflict,
    assign_governance_role,
    create_policy,
    create_policy_version,
    declare_conflict,
    decide_policy_version,
    record_policy_review,
    resolve_conflict,
    retire_policy,
    revoke_governance_role,
    submit_policy_version,
    update_draft_policy_version,
)


User = get_user_model()


class GovernanceServiceTestCase(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="governance_root",
            email="root@example.com",
            password="test-password",
        )

        GovernanceAssignment.objects.create(
            user=self.admin,
            role=GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR,
            assigned_by=self.admin,
        )

        self.author = User.objects.create_user(
            username="policy_author",
            email="author@example.com",
            password="test-password",
        )

        self.reviewer = User.objects.create_user(
            username="policy_reviewer",
            email="reviewer@example.com",
            password="test-password",
        )

        self.approver = User.objects.create_user(
            username="policy_approver",
            email="approver@example.com",
            password="test-password",
        )

        self.adopter = User.objects.create_user(
            username="policy_adopter",
            email="adopter@example.com",
            password="test-password",
        )

        self.conflict_officer = User.objects.create_user(
            username="conflict_officer",
            email="officer@example.com",
            password="test-password",
        )

        self.outsider = User.objects.create_user(
            username="outsider",
            email="outsider@example.com",
            password="test-password",
        )

        self.assign(
            self.author,
            GovernanceAssignment.Role.POLICY_AUTHOR,
        )
        self.assign(
            self.reviewer,
            GovernanceAssignment.Role.POLICY_REVIEWER,
        )
        self.assign(
            self.approver,
            GovernanceAssignment.Role.POLICY_APPROVER,
        )
        self.assign(
            self.adopter,
            GovernanceAssignment.Role.POLICY_ADOPTER,
        )
        self.assign(
            self.conflict_officer,
            GovernanceAssignment.Role.CONFLICT_OFFICER,
        )

        self.policy = create_policy(
            actor=self.author,
            title="Editorial Independence Policy",
            slug="editorial-independence",
            initial_content="Initial institutional policy.",
        )

        self.version = self.policy.versions.get(version_number=1)

    def assign(self, user, role):
        return assign_governance_role(
            actor=self.admin,
            user=user,
            role=role,
        )

    def submit_and_approve(self, version):
        submit_policy_version(
            actor=version.authored_by,
            version_id=version.pk,
        )

        record_policy_review(
            actor=self.reviewer,
            version_id=version.pk,
            rationale="The proposed policy has been reviewed.",
        )

        decide_policy_version(
            actor=self.approver,
            version_id=version.pk,
            approved=True,
            rationale="The policy meets institutional requirements.",
        )

    #     def test_superuser_can_bootstrap_governance_roles(self):
    #         assignment = assign_governance_role(
    #             actor=self.admin,
    #             user=self.outsider,
    #             role=GovernanceAssignment.Role.POLICY_AUTHOR,
    #         )
    #
    #         self.assertTrue(assignment.is_active)
    #
    #     def test_non_authorized_user_cannot_assign_roles(self):
    #         with self.assertRaises(PermissionDenied):
    #             assign_governance_role(
    #                 actor=self.outsider,
    #                 user=self.outsider,
    #                 role=GovernanceAssignment.Role.POLICY_AUTHOR,
    #             )
    #
    #     def test_users_cannot_appoint_themselves(self):
    #         with self.assertRaises(ValidationError):
    #             assign_governance_role(
    #                 actor=self.admin,
    #                 user=self.admin,
    #                 role=GovernanceAssignment.Role.POLICY_AUTHOR,
    #             )
    #
    #     def test_only_superuser_can_appoint_governance_administrator(self):
    #         manager = User.objects.create_user(
    #             username="governance_manager",
    #             password="test-password",
    #         )
    #
    #         self.assign(
    #             manager,
    #             GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR,
    #         )
    #
    #         target = User.objects.create_user(
    #             username="new_governance_admin",
    #             email="new_governance_admin@example.com",
    #             password="test-password",
    #         )
    #
    #         with self.assertRaises(PermissionDenied):
    #             assign_governance_role(
    #                 actor=manager,
    #                 user=target,
    #                 role=GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR,
    #             )
    def test_governance_administrator_can_appoint_governance_roles(self):
        assignment = self.assign(
            self.outsider,
            GovernanceAssignment.Role.POLICY_AUTHOR,
        )

        self.assertTrue(assignment.is_active)

    def test_superuser_without_governance_appointment_has_no_authority(self):
        technical_admin = User.objects.create_superuser(
            username="technical_admin",
            email="technical_admin@example.com",
            password="test-password",
        )

        with self.assertRaises(PermissionDenied):
            assign_governance_role(
                actor=technical_admin,
                user=self.outsider,
                role=GovernanceAssignment.Role.POLICY_AUTHOR,
            )

    def test_governance_administrator_can_appoint_another_administrator(self):
        manager = User.objects.create_user(
            username="governance_manager",
            password="test-password",
        )

        self.assign(
            manager,
            GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR,
        )

        target = User.objects.create_user(
            username="new_governance_admin",
            email="new_governance_admin@example.com",
            password="test-password",
        )

        assignment = assign_governance_role(
            actor=manager,
            user=target,
            role=GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR,
        )

        self.assertTrue(assignment.is_active)
        self.assertEqual(assignment.user, target)

    def test_governance_administrator_cannot_appoint_themselves(self):
        with self.assertRaises(ValidationError):
            assign_governance_role(
                actor=self.admin,
                user=self.admin,
                role=GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR,
            )

    def test_governance_administrator_can_revoke_another_administrator(self):
        manager = User.objects.create_user(
            username="second_governance_admin",
            password="test-password",
        )

        assignment = self.assign(
            manager,
            GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR,
        )

        revoke_governance_role(
            actor=self.admin,
            assignment_id=assignment.pk,
            reason="Appointment concluded.",
        )

        assignment.refresh_from_db()

        self.assertFalse(assignment.is_active)
        self.assertEqual(assignment.revoked_by, self.admin)

    def test_non_administrator_cannot_revoke_governance_appointments(self):
        assignment = GovernanceAssignment.objects.get(
            user=self.author,
            role=GovernanceAssignment.Role.POLICY_AUTHOR,
        )

        with self.assertRaises(PermissionDenied):
            revoke_governance_role(
                actor=self.outsider,
                assignment_id=assignment.pk,
                reason="Unauthorized revocation attempt.",
            )

        assignment.refresh_from_db()
        self.assertTrue(assignment.is_active)

    def test_revocation_preserves_appointment_history(self):
        assignment = GovernanceAssignment.objects.get(
            user=self.author,
            role=GovernanceAssignment.Role.POLICY_AUTHOR,
        )

        revoke_governance_role(
            actor=self.admin,
            assignment_id=assignment.pk,
            reason="Appointment concluded.",
        )

        assignment.refresh_from_db()

        self.assertFalse(assignment.is_active)
        self.assertEqual(assignment.revoked_by, self.admin)
        self.assertIsNotNone(assignment.revoked_at)

    def test_duplicate_active_assignment_is_rejected(self):
        with self.assertRaises(ValidationError):
            self.assign(
                self.author,
                GovernanceAssignment.Role.POLICY_AUTHOR,
            )

    def test_policy_creation_creates_initial_version(self):
        self.assertEqual(self.policy.versions.count(), 1)
        self.assertEqual(self.version.version_number, 1)
        self.assertEqual(
            self.version.status,
            GovernancePolicyVersion.Status.DRAFT,
        )

    def test_unauthorized_user_cannot_create_policy(self):
        with self.assertRaises(PermissionDenied):
            create_policy(
                actor=self.outsider,
                title="Unauthorized policy",
                slug="unauthorized-policy",
                initial_content="Content",
            )

    def test_new_version_increments_version_number(self):
        version = create_policy_version(
            actor=self.author,
            policy_id=self.policy.pk,
            title="Editorial Independence Policy",
            content="Revised policy content.",
            change_summary="Clarified independence requirements.",
        )

        self.assertEqual(version.version_number, 2)

    def test_only_drafts_can_be_updated(self):
        submit_policy_version(
            actor=self.author,
            version_id=self.version.pk,
        )

        with self.assertRaises(ValidationError):
            update_draft_policy_version(
                actor=self.author,
                version_id=self.version.pk,
                title="Modified",
                content="Modified content",
            )

    def test_only_author_or_governance_admin_can_edit_draft(self):
        with self.assertRaises(PermissionDenied):
            update_draft_policy_version(
                actor=self.outsider,
                version_id=self.version.pk,
                title="Modified",
                content="Modified content",
            )

    def test_author_cannot_review_own_policy(self):
        submit_policy_version(
            actor=self.author,
            version_id=self.version.pk,
        )

        with self.assertRaises(PermissionDenied):
            record_policy_review(
                actor=self.author,
                version_id=self.version.pk,
                rationale="Self-review attempt.",
            )

    def test_author_cannot_approve_own_policy(self):
        submit_policy_version(
            actor=self.author,
            version_id=self.version.pk,
        )

        with self.assertRaises(PermissionDenied):
            decide_policy_version(
                actor=self.author,
                version_id=self.version.pk,
                approved=True,
                rationale="Self-approval attempt.",
            )

    def test_approval_requires_independent_review(self):
        submit_policy_version(
            actor=self.author,
            version_id=self.version.pk,
        )

        with self.assertRaises(ValidationError):
            decide_policy_version(
                actor=self.approver,
                version_id=self.version.pk,
                approved=True,
                rationale="Attempted approval without review.",
            )

        record_policy_review(
            actor=self.reviewer,
            version_id=self.version.pk,
            rationale="Independent review completed.",
        )

        decision = decide_policy_version(
            actor=self.approver,
            version_id=self.version.pk,
            approved=True,
            rationale="Approved after independent review.",
        )

        self.assertEqual(
            decision.outcome,
            GovernanceDecision.Outcome.APPROVED,
        )

    def test_adoption_requires_independent_adopter(self):
        self.submit_and_approve(self.version)

        with self.assertRaises(PermissionDenied):
            adopt_policy_version(
                actor=self.approver,
                version_id=self.version.pk,
                rationale="Attempted self-adoption.",
            )

    def test_approved_version_can_be_adopted(self):
        self.submit_and_approve(self.version)

        adopt_policy_version(
            actor=self.adopter,
            version_id=self.version.pk,
            rationale="Adopted as institutional policy.",
        )

        self.version.refresh_from_db()

        self.assertEqual(
            self.version.status,
            GovernancePolicyVersion.Status.ACTIVE,
        )
        self.assertIsNotNone(self.version.effective_at)
        self.assertIsNotNone(self.version.adopted_at)

    def test_new_adoption_supersedes_previous_version(self):
        self.submit_and_approve(self.version)

        adopt_policy_version(
            actor=self.adopter,
            version_id=self.version.pk,
            rationale="Initial adoption.",
        )

        second = create_policy_version(
            actor=self.author,
            policy_id=self.policy.pk,
            title="Editorial Independence Policy",
            content="Second version.",
            change_summary="First amendment.",
        )

        self.submit_and_approve(second)

        adopt_policy_version(
            actor=self.adopter,
            version_id=second.pk,
            rationale="Adopted amended policy.",
        )

        self.version.refresh_from_db()
        second.refresh_from_db()

        self.assertEqual(
            self.version.status,
            GovernancePolicyVersion.Status.SUPERSEDED,
        )
        self.assertEqual(
            second.status,
            GovernancePolicyVersion.Status.ACTIVE,
        )

    def test_policy_can_be_retired(self):
        self.submit_and_approve(self.version)

        adopt_policy_version(
            actor=self.adopter,
            version_id=self.version.pk,
            rationale="Initial adoption.",
        )

        retire_policy(
            actor=self.admin,
            policy_id=self.policy.pk,
            rationale="Policy no longer required.",
        )

        self.version.refresh_from_db()

        self.assertEqual(
            self.version.status,
            GovernancePolicyVersion.Status.RETIRED,
        )
        self.assertIsNotNone(self.version.retired_at)

    def test_conflict_can_be_declared(self):
        conflict = declare_conflict(
            actor=self.author,
            description="I have a professional relationship with an affected party.",
            related_policy_version=self.version,
        )

        self.assertEqual(conflict.declarant, self.author)
        self.assertEqual(conflict.related_policy_version, self.version)

    def test_conflict_officer_cannot_assess_own_declaration(self):
        conflict = declare_conflict(
            actor=self.conflict_officer,
            description="Potential institutional conflict.",
        )

        with self.assertRaises(PermissionDenied):
            assess_conflict(
                actor=self.conflict_officer,
                conflict_id=conflict.pk,
                status=ConflictOfInterest.Status.RECUSAL_REQUIRED,
            )

    def test_conflict_officer_can_require_recusal(self):
        conflict = declare_conflict(
            actor=self.author,
            description="A relationship may affect impartiality.",
            related_policy_version=self.version,
        )

        assess_conflict(
            actor=self.conflict_officer,
            conflict_id=conflict.pk,
            status=ConflictOfInterest.Status.RECUSAL_REQUIRED,
            mitigation_notes="The declarant must not participate.",
        )

        conflict.refresh_from_db()

        self.assertEqual(
            conflict.status,
            ConflictOfInterest.Status.RECUSAL_REQUIRED,
        )

    def test_recused_actor_cannot_approve_policy(self):
        conflict = declare_conflict(
            actor=self.approver,
            description="A personal interest affects this decision.",
            related_policy_version=self.version,
        )

        assess_conflict(
            actor=self.conflict_officer,
            conflict_id=conflict.pk,
            status=ConflictOfInterest.Status.RECUSAL_REQUIRED,
        )

        submit_policy_version(
            actor=self.author,
            version_id=self.version.pk,
        )

        with self.assertRaises(PermissionDenied):
            decide_policy_version(
                actor=self.approver,
                version_id=self.version.pk,
                approved=True,
                rationale="Attempted approval despite recusal.",
            )

    def test_conflict_resolution_preserves_history(self):
        conflict = declare_conflict(
            actor=self.author,
            description="Potential conflict.",
        )

        assess_conflict(
            actor=self.conflict_officer,
            conflict_id=conflict.pk,
            status=ConflictOfInterest.Status.MITIGATION_REQUIRED,
            mitigation_notes="Mitigation was required.",
        )

        resolve_conflict(
            actor=self.conflict_officer,
            conflict_id=conflict.pk,
            resolution_notes="Mitigation completed.",
        )

        conflict.refresh_from_db()

        self.assertEqual(
            conflict.status,
            ConflictOfInterest.Status.RESOLVED,
        )
        self.assertIsNotNone(conflict.resolved_at)

    def test_governance_operations_create_audit_events(self):
        self.assertTrue(
            GovernanceAuditEvent.objects.filter(
                event_type=GovernanceAuditEvent.EventType.POLICY_CREATED,
                policy=self.policy,
            ).exists()
        )

        self.assertTrue(
            GovernanceAuditEvent.objects.filter(
                event_type=GovernanceAuditEvent.EventType.VERSION_CREATED,
                policy_version=self.version,
            ).exists()
        )

    def test_audit_events_cannot_be_updated(self):
        event = GovernanceAuditEvent.objects.first()

        with self.assertRaises(ValidationError):
            event.save()

    def test_audit_events_cannot_be_deleted(self):
        event = GovernanceAuditEvent.objects.first()

        with self.assertRaises(ValidationError):
            event.delete()

    def test_review_can_request_revision_without_mutating_submitted_version(self):
        original_content = self.version.content

        submit_policy_version(actor=self.author, version_id=self.version.pk)

        self.version.refresh_from_db()
        original_submitted_at = self.version.submitted_at
        original_content = self.version.content

        record_policy_review(
            actor=self.reviewer,
            version_id=self.version.pk,
            rationale="Further clarification required.",
            defer=True,
        )

        self.version.refresh_from_db()

        self.assertEqual(
            self.version.status,
            GovernancePolicyVersion.Status.REVISION_REQUESTED,
        )
        self.assertEqual(self.version.content, original_content)
        self.assertEqual(self.version.submitted_at, original_submitted_at)

        with self.assertRaises(ValidationError):
            update_draft_policy_version(
                actor=self.author,
                version_id=self.version.pk,
                title="Modified",
                content="Modified content",
            )

        self.assertEqual(self.version.content, original_content)
        self.assertEqual(self.version.submitted_at, original_submitted_at)

        with self.assertRaises(ValidationError):
            update_draft_policy_version(
                actor=self.author,
                version_id=self.version.pk,
                title="Modified",
                content="Modified content",
            )

    def test_division_policy_requires_and_stores_division_target(self):
        division = EditorialDivision.objects.get(slug="ideas-perspectives")

        policy = create_policy(
            actor=self.author,
            title="Division Policy",
            slug="division-policy",
            scope=Scope.DIVISION,
            division=division,
            initial_content="Division-specific rules.",
        )

        self.assertEqual(policy.scope, Scope.DIVISION)
        self.assertEqual(policy.division, division)
        self.assertIsNone(policy.organization)

    def test_division_policy_without_target_is_rejected(self):
        with self.assertRaises(ValidationError):
            create_policy(
                actor=self.author,
                title="Invalid Division Policy",
                slug="invalid-division-policy",
                scope=Scope.DIVISION,
                initial_content="This policy has no division.",
            )

    def test_platform_policy_cannot_have_division_target(self):
        division = EditorialDivision.objects.get(slug="ideas-perspectives")

        with self.assertRaises(ValidationError):
            create_policy(
                actor=self.author,
                title="Invalid Platform Policy",
                slug="invalid-platform-policy",
                scope=Scope.PLATFORM,
                division=division,
                initial_content="This target is not permitted.",
            )

    def test_submitted_policy_version_content_cannot_be_changed_directly(self):
        submit_policy_version(
            actor=self.author,
            version_id=self.version.pk,
        )

        self.version.refresh_from_db()
        self.version.content = "Tampered submitted content."

        with self.assertRaises(ValidationError):
            self.version.save()

        self.version.refresh_from_db()
        self.assertEqual(
            self.version.content,
            "Initial institutional policy.",
        )

    def test_submitted_policy_version_cannot_be_reopened_as_draft(self):
        submit_policy_version(
            actor=self.author,
            version_id=self.version.pk,
        )

        self.version.refresh_from_db()
        self.version.status = GovernancePolicyVersion.Status.DRAFT

        with self.assertRaises(ValidationError):
            self.version.save()

    def test_conflict_cannot_be_dismissed_during_assessment(self):
        conflict = declare_conflict(
            actor=self.author,
            description="Potential conflict requiring assessment.",
        )

        with self.assertRaises(ValidationError):
            assess_conflict(
                actor=self.conflict_officer,
                conflict_id=conflict.pk,
                status=ConflictOfInterest.Status.DISMISSED,
            )

        conflict.refresh_from_db()
        self.assertEqual(
            conflict.status,
            ConflictOfInterest.Status.DECLARED,
        )
        self.assertIsNone(conflict.resolved_at)

    def test_conflict_can_be_dismissed_through_resolution(self):
        conflict = declare_conflict(
            actor=self.author,
            description="Potential conflict requiring formal dismissal.",
        )

        assess_conflict(
            actor=self.conflict_officer,
            conflict_id=conflict.pk,
            status=ConflictOfInterest.Status.ACCEPTED,
        )

        resolve_conflict(
            actor=self.conflict_officer,
            conflict_id=conflict.pk,
            resolution_notes="The declaration was reviewed and found inapplicable.",
            dismissed=True,
        )

        conflict.refresh_from_db()

        self.assertEqual(
            conflict.status,
            ConflictOfInterest.Status.DISMISSED,
        )
        self.assertEqual(conflict.resolved_by, self.conflict_officer)
        self.assertIsNotNone(conflict.resolved_at)

        audit_event = GovernanceAuditEvent.objects.filter(
            event_type=GovernanceAuditEvent.EventType.CONFLICT_RESOLVED,
            conflict=conflict,
        ).latest("created_at")

        self.assertIn("Dismissed", audit_event.description)
