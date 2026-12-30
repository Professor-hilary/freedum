from django.db import transaction
from django.utils import timezone
from governance.models import GovernanceAssignment
from governance.services import has_active_governance_role

from .models import (
    Membership,
    Organization,
    OrganizationVerificationEvent,
)


def _lock_organization(organization):
    return Organization.objects.select_for_update().get(pk=organization.pk)


def _require_organization_manager(*, organization, actor):
    authorized = Membership.objects.filter(
        organization=organization,
        user=actor,
        role__in=[
            Membership.Role.OWNER,
            Membership.Role.ADMINISTRATOR,
        ],
        status=Membership.Status.ACTIVE,
    ).exists()

    if not authorized:
        raise PermissionError(
            "Only active organization owners and administrators "
            "can manage memberships."
        )


@transaction.atomic
def create_organization(
    *,
    created_by,
    name,
    slug,
    organization_type=Organization.OrganizationType.OTHER,
    description="",
    website="",
    location="",
):
    organization = Organization(
        name=name,
        slug=slug,
        organization_type=organization_type,
        description=description,
        website=website,
        location=location,
        created_by=created_by,
    )

    organization.full_clean()
    organization.save()

    Membership.objects.create(
        organization=organization,
        user=created_by,
        role=Membership.Role.OWNER,
        status=Membership.Status.ACTIVE,
        joined_at=timezone.now(),
    )

    return organization


@transaction.atomic
def invite_member(*, organization, actor, user):
    organization = _lock_organization(organization)

    _require_organization_manager(
        organization=organization,
        actor=actor,
    )

    membership = Membership.objects.filter(
        organization=organization,
        user=user,
    ).first()

    if membership is not None:
        if membership.status != Membership.Status.REMOVED:
            raise ValueError("This user already has a membership in the organization.")

        membership.role = Membership.Role.MEMBER
        membership.status = Membership.Status.PENDING
        membership.joined_at = None
        membership.removed_at = None
        membership.removed_by = None

        membership.full_clean()
        membership.save(
            update_fields=[
                "role",
                "status",
                "joined_at",
                "removed_at",
                "removed_by",
                "updated_at",
            ]
        )

        return membership

    membership = Membership(
        organization=organization,
        user=user,
        role=Membership.Role.MEMBER,
        status=Membership.Status.PENDING,
    )

    membership.full_clean()
    membership.save()

    return membership


@transaction.atomic
def activate_membership(*, organization, actor, user):
    organization = _lock_organization(organization)

    _require_organization_manager(
        organization=organization,
        actor=actor,
    )

    membership = Membership.objects.select_for_update().get(
        organization=organization,
        user=user,
    )

    if membership.status != Membership.Status.PENDING:
        raise ValueError("Only pending memberships can be activated.")

    membership.status = Membership.Status.ACTIVE
    membership.joined_at = timezone.now()

    membership.full_clean()
    membership.save(
        update_fields=[
            "status",
            "joined_at",
            "updated_at",
        ]
    )

    return membership


@transaction.atomic
def suspend_membership(*, organization, actor, user):
    organization = _lock_organization(organization)

    _require_organization_manager(
        organization=organization,
        actor=actor,
    )

    if actor.pk == user.pk:
        raise ValueError(
            "You cannot suspend your own membership. "
            "Transfer ownership before leaving the organization."
        )

    membership = Membership.objects.select_for_update().get(
        organization=organization,
        user=user,
    )

    if membership.status != Membership.Status.ACTIVE:
        raise ValueError("Only active memberships can be suspended.")

    if membership.role == Membership.Role.OWNER:
        actor_membership = Membership.objects.get(
            organization=organization,
            user=actor,
        )

        if actor_membership.role != Membership.Role.OWNER:
            raise PermissionError("Only an owner can suspend another owner.")

        active_owners = Membership.objects.filter(
            organization=organization,
            role=Membership.Role.OWNER,
            status=Membership.Status.ACTIVE,
        ).count()

        if active_owners <= 1:
            raise ValueError("An organization must retain at least one active owner.")

    membership.status = Membership.Status.SUSPENDED

    membership.full_clean()
    membership.save(update_fields=["status", "updated_at"])

    return membership


@transaction.atomic
def change_membership_role(
    *,
    organization,
    actor,
    user,
    new_role,
):
    organization = _lock_organization(organization)

    _require_organization_manager(
        organization=organization,
        actor=actor,
    )

    valid_roles = Membership.Role.values

    if new_role not in valid_roles:
        raise ValueError("Invalid membership role.")

    actor_membership = Membership.objects.get(
        organization=organization,
        user=actor,
    )

    membership = Membership.objects.select_for_update().get(
        organization=organization,
        user=user,
    )

    if membership.status != Membership.Status.ACTIVE:
        raise ValueError("Only active memberships can have their roles changed.")

    if membership.role == new_role:
        return membership

    if actor_membership.role != Membership.Role.OWNER:
        if (
            membership.role != Membership.Role.MEMBER
            or new_role != Membership.Role.MEMBER
        ):
            raise PermissionError("Only an owner can change elevated membership roles.")

    if membership.role == Membership.Role.OWNER:
        raise ValueError("Ownership changes must use the ownership transfer operation.")

    if new_role == Membership.Role.OWNER:
        raise ValueError("Ownership changes must use the ownership transfer operation.")

    membership.role = new_role
    membership.full_clean()
    membership.save(update_fields=["role", "updated_at"])

    return membership


@transaction.atomic
def transfer_ownership(*, organization, actor, new_owner):
    organization = _lock_organization(organization)

    if actor.pk == new_owner.pk:
        raise ValueError("You cannot transfer ownership to yourself.")

    outgoing_owner = Membership.objects.select_for_update().get(
        organization=organization,
        user=actor,
    )

    incoming_owner = Membership.objects.select_for_update().get(
        organization=organization,
        user=new_owner,
    )

    if outgoing_owner.role != Membership.Role.OWNER:
        raise PermissionError("Only an owner can transfer ownership.")

    if outgoing_owner.status != Membership.Status.ACTIVE:
        raise PermissionError("Only an active owner can transfer ownership.")

    if incoming_owner.status != Membership.Status.ACTIVE:
        raise ValueError("The new owner must have an active membership.")

    if incoming_owner.role == Membership.Role.OWNER:
        raise ValueError("The selected member is already an owner.")

    incoming_owner.role = Membership.Role.OWNER
    incoming_owner.full_clean()
    incoming_owner.save(update_fields=["role", "updated_at"])

    outgoing_owner.role = Membership.Role.ADMINISTRATOR
    outgoing_owner.full_clean()
    outgoing_owner.save(update_fields=["role", "updated_at"])

    return incoming_owner


@transaction.atomic
def remove_membership(*, organization, actor, user):
    organization = _lock_organization(organization)

    _require_organization_manager(
        organization=organization,
        actor=actor,
    )

    if actor.pk == user.pk:
        raise ValueError(
            "You cannot remove your own membership. "
            "Transfer ownership or use an appropriate departure process."
        )

    actor_membership = Membership.objects.get(
        organization=organization,
        user=actor,
    )

    membership = Membership.objects.select_for_update().get(
        organization=organization,
        user=user,
    )

    if membership.status not in [
        Membership.Status.PENDING,
        Membership.Status.ACTIVE,
        Membership.Status.SUSPENDED,
    ]:
        raise ValueError("This membership cannot be removed.")

    if membership.role == Membership.Role.OWNER:
        raise ValueError("Transfer ownership before removing an owner.")

    if (
        actor_membership.role == Membership.Role.ADMINISTRATOR
        and membership.role == Membership.Role.ADMINISTRATOR
    ):
        raise PermissionError("Administrators cannot remove other administrators.")

    membership.status = Membership.Status.REMOVED
    membership.removed_at = timezone.now()
    membership.removed_by = actor

    membership.full_clean()
    membership.save(
        update_fields=[
            "status",
            "removed_at",
            "removed_by",
            "updated_at",
        ]
    )

    return membership


@transaction.atomic
def update_organization_profile(
    *,
    organization,
    actor,
    **changes,
):
    organization = _lock_organization(organization)

    _require_organization_manager(
        organization=organization,
        actor=actor,
    )

    allowed_fields = {
        "name",
        "slug",
        "organization_type",
        "description",
        "website",
        "location",
        "is_public",
    }

    invalid_fields = set(changes) - allowed_fields

    if invalid_fields:
        raise ValueError(
            f"Unsupported organization fields: " f"{', '.join(sorted(invalid_fields))}"
        )

    if not changes:
        return organization

    for field, value in changes.items():
        setattr(organization, field, value)

    organization.full_clean()
    organization.save(
        update_fields=[
            *changes.keys(),
            "updated_at",
        ]
    )

    return organization


@transaction.atomic
def request_organization_verification(
    *,
    organization,
    actor,
    notes="",
):
    organization = _lock_organization(organization)

    _require_organization_manager(
        organization=organization,
        actor=actor,
    )

    if organization.verification_status not in [
        Organization.VerificationStatus.UNVERIFIED,
        Organization.VerificationStatus.REJECTED,
    ]:
        raise ValueError(
            "Only unverified or previously rejected organizations "
            "can request verification."
        )

    previous_status = organization.verification_status

    organization.verification_status = Organization.VerificationStatus.PENDING

    organization.full_clean()
    organization.save(
        update_fields=[
            "verification_status",
            "updated_at",
        ]
    )

    return OrganizationVerificationEvent.objects.create(
        organization=organization,
        previous_status=previous_status,
        new_status=Organization.VerificationStatus.PENDING,
        actor=actor,
        notes=notes,
    )


@transaction.atomic
def decide_organization_verification(
    *,
    organization,
    actor,
    decision,
    notes="",
):
    if not has_active_governance_role(
        actor,
        GovernanceAssignment.Role.GOVERNANCE_ADMINISTRATOR,
    ):
        raise PermissionError(
            "Only active Governance Administrators can decide "
            "organization verification requests."
        )

    if decision not in [
        Organization.VerificationStatus.VERIFIED,
        Organization.VerificationStatus.REJECTED,
    ]:
        raise ValueError("Invalid verification decision.")

    organization = _lock_organization(organization)

    if organization.verification_status != Organization.VerificationStatus.PENDING:
        raise ValueError("Only pending verification requests can receive a decision.")

    previous_status = organization.verification_status
    organization.verification_status = decision

    organization.full_clean()
    organization.save(
        update_fields=[
            "verification_status",
            "updated_at",
        ]
    )

    return OrganizationVerificationEvent.objects.create(
        organization=organization,
        previous_status=previous_status,
        new_status=decision,
        actor=actor,
        notes=notes,
    )
