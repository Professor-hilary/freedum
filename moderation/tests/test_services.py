from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase

from profiles.models import Profile

from moderation.models import (
    ModerationAction,
    ModerationActionReversal,
    ModerationAppeal,
    ModerationAssignment,
    ModerationAuditEvent,
    ModerationCase,
    ModerationReport,
)
from moderation.services import (
    assign_moderation_role,
    create_case,
    create_report,
    decide_moderation_report,
    review_moderation_appeal,
    revoke_moderation_role,
    start_moderation_appeal_review,
    submit_case_for_decision,
    submit_moderation_appeal,
    withdraw_moderation_appeal,
    withdraw_report,
)


User = get_user_model()


class ModerationServiceTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="moderation_admin",
            email="admin@example.com",
            password="TestPassword123!",
        )

        self.investigator = User.objects.create_user(
            username="investigator",
            email="investigator@example.com",
            password="TestPassword123!",
        )

        self.reporter = User.objects.create_user(
            username="reporter",
            email="reporter@example.com",
            password="TestPassword123!",
        )

        self.target_user = User.objects.create_user(
            username="reported_user",
            email="target@example.com",
            password="TestPassword123!",
        )

        self.decision_maker = User.objects.create_user(
            username="decision_maker",
            email="decision@example.com",
            password="TestPassword123!",
        )

        self.appeal_reviewer = User.objects.create_user(
            username="appeal_reviewer",
            email="appeal@example.com",
            password="TestPassword123!",
        )

        self.target_profile = Profile.objects.create(
            user=self.target_user,
            display_name="Reported Contributor",
        )

    def create_action_and_appeal(self):
        assign_moderation_role(
            actor=self.admin,
            user=self.investigator,
            role=ModerationAssignment.Role.INVESTIGATOR,
        )

        assign_moderation_role(
            actor=self.admin,
            user=self.decision_maker,
            role=ModerationAssignment.Role.DECISION_MAKER,
        )

        assign_moderation_role(
            actor=self.admin,
            user=self.appeal_reviewer,
            role=ModerationAssignment.Role.APPEAL_REVIEWER,
        )

        report = create_report(
            reporter=self.reporter,
            target_type=ModerationReport.TargetType.PROFILE,
            target=self.target_profile,
            reason=ModerationReport.Reason.OTHER,
            description="A report requiring formal moderation.",
        )

        case = create_case(
            actor=self.investigator,
            report=report,
            summary="Investigation of reported profile.",
            priority=ModerationCase.Priority.NORMAL,
        )

        submit_case_for_decision(
            actor=self.investigator,
            case=case,
        )

        action = decide_moderation_report(
            actor=self.decision_maker,
            report=report,
            finding=ModerationAction.Finding.VIOLATION,
            action_type=ModerationAction.ActionType.WARNING,
            rationale="The reported conduct violates platform policy.",
        )

        appeal = submit_moderation_appeal(
            actor=self.target_user,
            action=action,
            reason="I disagree with the finding and request independent review.",
        )

        return report, case, action, appeal

    # ---------------------------------------------------------
    # Moderator appointments
    # ---------------------------------------------------------

    def test_superuser_can_assign_moderation_role(self):
        assignment = assign_moderation_role(
            actor=self.admin,
            user=self.investigator,
            role=ModerationAssignment.Role.INVESTIGATOR,
        )

        self.assertEqual(assignment.user, self.investigator)
        self.assertIsNone(assignment.revoked_at)

        self.assertTrue(
            ModerationAuditEvent.objects.filter(
                event_type="moderator.role_assigned",
                actor=self.admin,
                case__isnull=True,
            ).exists()
        )

    def test_non_superuser_cannot_assign_moderation_role(self):
        with self.assertRaises(PermissionDenied):
            assign_moderation_role(
                actor=self.investigator,
                user=self.reporter,
                role=ModerationAssignment.Role.INVESTIGATOR,
            )

    def test_duplicate_active_moderation_role_is_rejected(self):
        assign_moderation_role(
            actor=self.admin,
            user=self.investigator,
            role=ModerationAssignment.Role.INVESTIGATOR,
        )

        with self.assertRaises(ValidationError):
            assign_moderation_role(
                actor=self.admin,
                user=self.investigator,
                role=ModerationAssignment.Role.INVESTIGATOR,
            )

    def test_moderation_role_revocation_preserves_history(self):
        assignment = assign_moderation_role(
            actor=self.admin,
            user=self.investigator,
            role=ModerationAssignment.Role.INVESTIGATOR,
        )

        revoke_moderation_role(
            actor=self.admin,
            assignment=assignment,
        )

        assignment.refresh_from_db()

        self.assertIsNotNone(assignment.revoked_at)
        self.assertEqual(assignment.revoked_by, self.admin)

        self.assertTrue(
            ModerationAssignment.objects.filter(
                pk=assignment.pk,
                revoked_at__isnull=False,
            ).exists()
        )

    # ---------------------------------------------------------
    # Report submission
    # ---------------------------------------------------------

    def test_user_can_submit_report_against_profile(self):
        report = create_report(
            reporter=self.reporter,
            target_type=ModerationReport.TargetType.PROFILE,
            target=self.target_profile,
            reason=ModerationReport.Reason.OTHER,
            description="This profile contains misleading information.",
        )

        self.assertEqual(report.reporter, self.reporter)
        self.assertEqual(report.profile, self.target_profile)
        self.assertEqual(report.status, ModerationReport.Status.PENDING)
        self.assertIsNone(report.case_id)

        self.assertTrue(
            ModerationAuditEvent.objects.filter(
                event_type="report.submitted",
                actor=self.reporter,
            ).exists()
        )

    def test_user_cannot_report_their_own_account(self):
        with self.assertRaises(ValidationError):
            create_report(
                reporter=self.reporter,
                target_type=ModerationReport.TargetType.USER,
                target=self.reporter,
                reason=ModerationReport.Reason.OTHER,
                description="Self-report attempt.",
            )

    # ---------------------------------------------------------
    # Report withdrawal
    # ---------------------------------------------------------

    def test_reporter_can_withdraw_own_report(self):
        report = create_report(
            reporter=self.reporter,
            target_type=ModerationReport.TargetType.PROFILE,
            target=self.target_profile,
            reason=ModerationReport.Reason.SPAM,
            description="Spam activity.",
        )

        withdraw_report(
            actor=self.reporter,
            report=report,
        )

        report.refresh_from_db()

        self.assertEqual(report.status, ModerationReport.Status.WITHDRAWN)
        self.assertEqual(report.withdrawn_by, self.reporter)
        self.assertIsNotNone(report.withdrawn_at)

    def test_another_user_cannot_withdraw_report(self):
        report = create_report(
            reporter=self.reporter,
            target_type=ModerationReport.TargetType.PROFILE,
            target=self.target_profile,
            reason=ModerationReport.Reason.SPAM,
            description="Spam activity.",
        )

        with self.assertRaises(PermissionDenied):
            withdraw_report(
                actor=self.investigator,
                report=report,
            )

    # ---------------------------------------------------------
    # Case creation
    # ---------------------------------------------------------

    def test_assigned_investigator_can_create_case(self):
        assign_moderation_role(
            actor=self.admin,
            user=self.investigator,
            role=ModerationAssignment.Role.INVESTIGATOR,
        )

        report = create_report(
            reporter=self.reporter,
            target_type=ModerationReport.TargetType.PROFILE,
            target=self.target_profile,
            reason=ModerationReport.Reason.HARASSMENT,
            description="Reported harassment.",
        )

        case = create_case(
            actor=self.investigator,
            report=report,
            summary="Investigation into reported harassment.",
            priority=ModerationCase.Priority.HIGH,
        )

        report.refresh_from_db()

        self.assertEqual(case.opened_by, self.investigator)
        self.assertEqual(case.assigned_to, self.investigator)
        self.assertEqual(case.status, ModerationCase.Status.INVESTIGATING)
        self.assertEqual(report.case, case)
        self.assertEqual(
            report.status,
            ModerationReport.Status.UNDER_REVIEW,
        )
        self.assertEqual(len(case.reference), 12)

    def test_user_without_investigator_role_cannot_create_case(self):
        report = create_report(
            reporter=self.reporter,
            target_type=ModerationReport.TargetType.PROFILE,
            target=self.target_profile,
            reason=ModerationReport.Reason.OTHER,
            description="A report requiring investigation.",
        )

        with self.assertRaises(PermissionDenied):
            create_case(
                actor=self.investigator,
                report=report,
                summary="Unauthorized investigation.",
            )

        self.assertEqual(ModerationCase.objects.count(), 0)

    # ---------------------------------------------------------
    # Appeals and independent review
    # ---------------------------------------------------------

    def test_affected_profile_owner_can_appeal(self):
        report, case, action, appeal = self.create_action_and_appeal()

        self.assertEqual(appeal.appellant, self.target_user)
        self.assertEqual(appeal.action, action)
        self.assertEqual(
            appeal.status,
            ModerationAppeal.Status.SUBMITTED,
        )

        case.refresh_from_db()
        self.assertEqual(
            case.status,
            ModerationCase.Status.APPEALED,
        )

    def test_reporter_cannot_appeal_for_affected_person(self):
        _, _, action, _ = self.create_action_and_appeal()

        with self.assertRaises(PermissionDenied):
            submit_moderation_appeal(
                actor=self.reporter,
                action=action,
                reason="I submitted the original report.",
            )

    def test_duplicate_pending_appeal_is_rejected(self):
        _, _, action, _ = self.create_action_and_appeal()

        with self.assertRaises(ValidationError):
            submit_moderation_appeal(
                actor=self.target_user,
                action=action,
                reason="A second appeal.",
            )

    def test_appellant_can_withdraw_submitted_appeal(self):
        _, case, _, appeal = self.create_action_and_appeal()

        withdraw_moderation_appeal(
            actor=self.target_user,
            appeal=appeal,
        )

        appeal.refresh_from_db()
        case.refresh_from_db()

        self.assertEqual(
            appeal.status,
            ModerationAppeal.Status.WITHDRAWN,
        )
        self.assertIsNotNone(appeal.resolved_at)
        self.assertEqual(
            case.status,
            ModerationCase.Status.ACTIONED,
        )

    def test_another_user_cannot_withdraw_appeal(self):
        _, _, _, appeal = self.create_action_and_appeal()

        with self.assertRaises(PermissionDenied):
            withdraw_moderation_appeal(
                actor=self.reporter,
                appeal=appeal,
            )

    def test_investigator_cannot_review_appeal(self):
        _, _, _, appeal = self.create_action_and_appeal()

        # Give the investigator the appeal-reviewer role as well.
        # The conflict must still be rejected.
        assign_moderation_role(
            actor=self.admin,
            user=self.investigator,
            role=ModerationAssignment.Role.APPEAL_REVIEWER,
        )

        with self.assertRaises(PermissionDenied):
            start_moderation_appeal_review(
                actor=self.investigator,
                appeal=appeal,
            )

    def test_original_decision_maker_cannot_review_appeal(self):
        _, _, _, appeal = self.create_action_and_appeal()

        assign_moderation_role(
            actor=self.admin,
            user=self.decision_maker,
            role=ModerationAssignment.Role.APPEAL_REVIEWER,
        )

        with self.assertRaises(PermissionDenied):
            start_moderation_appeal_review(
                actor=self.decision_maker,
                appeal=appeal,
            )

    def test_independent_reviewer_can_start_appeal_review(self):
        _, _, _, appeal = self.create_action_and_appeal()

        start_moderation_appeal_review(
            actor=self.appeal_reviewer,
            appeal=appeal,
        )

        appeal.refresh_from_db()

        self.assertEqual(
            appeal.status,
            ModerationAppeal.Status.UNDER_REVIEW,
        )

    def test_independent_reviewer_can_uphold_appeal(self):
        _, case, _, appeal = self.create_action_and_appeal()

        start_moderation_appeal_review(
            actor=self.appeal_reviewer,
            appeal=appeal,
        )

        review_moderation_appeal(
            actor=self.appeal_reviewer,
            appeal=appeal,
            outcome=ModerationAppeal.Status.UPHELD,
            response="The original moderation decision is upheld.",
        )

        appeal.refresh_from_db()
        case.refresh_from_db()

        self.assertEqual(
            appeal.status,
            ModerationAppeal.Status.UPHELD,
        )
        self.assertEqual(appeal.reviewed_by, self.appeal_reviewer)
        self.assertIsNotNone(appeal.resolved_at)
        self.assertEqual(
            case.status,
            ModerationCase.Status.ACTIONED,
        )

    def test_overturned_appeal_creates_reversal_and_reopens_report(self):
        report, case, action, appeal = self.create_action_and_appeal()

        start_moderation_appeal_review(
            actor=self.appeal_reviewer,
            appeal=appeal,
        )

        review_moderation_appeal(
            actor=self.appeal_reviewer,
            appeal=appeal,
            outcome=ModerationAppeal.Status.OVERTURNED,
            response="The original decision is overturned following review.",
        )

        appeal.refresh_from_db()
        report.refresh_from_db()
        case.refresh_from_db()

        self.assertEqual(
            appeal.status,
            ModerationAppeal.Status.OVERTURNED,
        )
        self.assertEqual(appeal.reviewed_by, self.appeal_reviewer)

        self.assertTrue(
            ModerationActionReversal.objects.filter(
                action=action,
                appeal=appeal,
                reversed_by=self.appeal_reviewer,
            ).exists()
        )

        self.assertEqual(
            report.status,
            ModerationReport.Status.UNDER_REVIEW,
        )
        self.assertEqual(
            case.status,
            ModerationCase.Status.INVESTIGATING,
        )

    def test_overturned_action_can_receive_a_fresh_decision(self):
        report, case, old_action, appeal = self.create_action_and_appeal()

        start_moderation_appeal_review(
            actor=self.appeal_reviewer,
            appeal=appeal,
        )

        review_moderation_appeal(
            actor=self.appeal_reviewer,
            appeal=appeal,
            outcome=ModerationAppeal.Status.OVERTURNED,
            response="The original decision is overturned.",
        )

        submit_case_for_decision(
            actor=self.investigator,
            case=case,
        )

        new_action = decide_moderation_report(
            actor=self.decision_maker,
            report=report,
            finding=ModerationAction.Finding.VIOLATION,
            action_type=ModerationAction.ActionType.WARNING,
            rationale="A fresh decision following independent appeal review.",
        )

        self.assertNotEqual(old_action.pk, new_action.pk)

        self.assertTrue(
            ModerationActionReversal.objects.filter(
                action=old_action,
            ).exists()
        )

        self.assertFalse(
            ModerationActionReversal.objects.filter(
                action=new_action,
            ).exists()
        )

        report.refresh_from_db()

        self.assertEqual(
            report.status,
            ModerationReport.Status.ACCEPTED,
        )
