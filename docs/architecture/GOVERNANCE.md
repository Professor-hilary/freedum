
# Freedum Governance Architecture

## Purpose

Governance establishes the institutional rules, authority structures,
decision-making procedures and accountability mechanisms of Freedum.

It defines how the institution governs itself.

Governance is a domain within the Freedum modular monolith. It does
not replace the operational responsibilities of other domains.

## Institutional separation

| Domain | Responsibility |
|---|---|
| Governance | Institutional authority, policies and accountability |
| Publishing | Articles, editorial review and publication |
| Moderation | Reports, investigations, enforcement and appeals |
| Organizations | Institutional identities and memberships |
| Portfolio | Projects, inventions and innovation records |
| Community | Social interactions and notifications |

Governance does not directly manipulate the internal state of these
domains. Cross-domain policy enforcement must be implemented through
explicit integration services.

## Constitutional principles

1. Institutional authority must be explicit.
2. Consequential decisions must identify their decision-maker.
3. Decisions must have recorded rationales.
4. Policy amendments must preserve previous versions.
5. Approval and adoption are separate institutional acts.
6. Policy authors cannot approve their own work.
7. Approvers cannot independently adopt the same policy version.
8. Conflicts of interest must be declared and assessed.
9. Recusal decisions must be respected by decision-making services.
10. Revoked appointments and superseded policies remain historical records.
11. Governance audit events are append-only through ordinary application
    operations.
12. Administrative staff status does not automatically confer governance
    authority.

## Governance appointments

Appointments are explicit and role-based.

Roles:

- Governance Administrator
- Policy Author
- Policy Reviewer
- Policy Approver
- Policy Adopter
- Conflict Officer
- Governance Auditor

Superusers may bootstrap the initial governance appointments.

Governance appointments are independent of organization memberships,
editorial assignments and moderation assignments.

## Policy lifecycle

DRAFT
  -> UNDER_REVIEW
  -> APPROVED
  -> ACTIVE
  -> SUPERSEDED or RETIRED

A rejected version remains a historical record. Further amendments
must be prepared as new versions.

A policy version becomes active only after approval and a separate
adoption decision.

Only one version of a policy may be active at a time.

## Policy version integrity

Policy content must not be overwritten after submission.

Amendments create new versions with sequential version numbers.

Historical versions and decisions are retained.

## Conflict of interest

Users may declare conflicts concerning a policy version or decision.

An independent Conflict Officer assesses declarations.

A recusal requirement prevents the affected user from participating
in the corresponding policy decision.

The declaration, assessment and resolution remain historical records.

## Audit

GovernanceAuditEvent records institutional actions.

Events identify the actor, action, relevant records and supporting
metadata.

Ordinary application operations cannot update or delete audit events.

Database-level protection against privileged direct SQL modification
is outside the initial application-level guarantee.

## Service boundary

Governance services are the authorized application interface for:

- Appointments and revocations
- Policy creation and amendment
- Submission and review
- Approval and rejection
- Adoption and retirement
- Conflict declarations and assessments
- Institutional audit recording

Views, APIs and administrative interfaces must use these services.

## Initial non-goals

- A legislative voting chamber or parliamentary seat system
- Public policy consultation workflows
- External legal certification
- Cryptographic audit immutability
- Automatic enforcement of every policy across all domains
- Organization-specific governance councils
- Automated conflict detection

These may be considered after the institutional foundation is stable.
