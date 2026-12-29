
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction

from governance.models import GovernanceAssignment, GovernanceAuditEvent


User = get_user_model()


class Command(BaseCommand):
    help = (
        "Perform the one-time bootstrap appointment of the first "
        "Governance Administrator."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--operator-email",
            required=True,
            help="Email address of the active Django superuser executing bootstrap.",
        )
        parser.add_argument(
            "--appointed-email",
            required=True,
            help="Email address of the account receiving governance authority.",
        )
        parser.add_argument(
            "--confirm",
            action="store_true",
            help="Confirm the institutional bootstrap appointment.",
        )

    def handle(self, *args, **options):
        operator_email = options["operator_email"].strip()
        appointed_email = options["appointed_email"].strip()

        if not options["confirm"]:
            raise CommandError(
                "Bootstrap not confirmed. Supply --confirm to proceed."
            )

        operator = User.objects.filter(
            email__iexact=operator_email,
            is_active=True,
            is_superuser=True,
        ).first()

        if operator is None:
            raise CommandError(
                "The operator must be an active Django superuser."
            )

        appointee = User.objects.filter(
            email__iexact=appointed_email,
            is_active=True,
        ).first()

        if appointee is None:
            raise CommandError(
                "The appointed account does not exist or is inactive."
            )

        administrator_role = (
            GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR
        )

        try:
            with transaction.atomic():
                # Serialize bootstrap attempts by locking active account rows.
                list(
                    User.objects.select_for_update()
                    .filter(is_active=True)
                    .order_by("pk")
                    .values_list("pk", flat=True)
                )

                # Recheck the operator and appointee inside the transaction.
                operator = User.objects.get(
                    pk=operator.pk,
                    is_active=True,
                    is_superuser=True,
                )

                appointee = User.objects.get(
                    pk=appointee.pk,
                    is_active=True,
                )

                if GovernanceAssignment.objects.filter(
                    role=administrator_role,
                    revoked_at__isnull=True,
                ).exists():
                    raise CommandError(
                        "A Governance Administrator already exists. "
                        "Use the institutional appointments interface."
                    )

                assignment = GovernanceAssignment.objects.create(
                    user=appointee,
                    role=administrator_role,
                    assigned_by=operator,
                )

                GovernanceAuditEvent.objects.create(
                    actor=operator,
                    event_type=(
                        GovernanceAuditEvent.EventType.ASSIGNMENT_CREATED
                    ),
                    description=(
                        "Initial Governance Administrator appointment "
                        "created through the one-time bootstrap procedure."
                    ),
                    assignment=assignment,
                    metadata={
                        "bootstrap": True,
                        "appointed_user_id": appointee.pk,
                        "operator_user_id": operator.pk,
                    },
                )

        except IntegrityError as exc:
            raise CommandError(
                "The bootstrap appointment could not be created. "
                "Check whether another bootstrap operation has already "
                "completed."
            ) from exc

        self.stdout.write(
            self.style.SUCCESS(
                "Initial Governance Administrator appointment created "
                f"for {appointee.email}."
            )
        )
