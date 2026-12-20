# Freedum — Domain Architecture

## 1. Product Identity

Freedum is an independent publishing and innovation institution dedicated to ideas, research, knowledge, engineering, enterprise, arts, culture, and social progress.

Its responsibilities are:

- Publish credible articles, essays, research, and commentary.
- Provide durable professional identities for contributors and institutions.
- Document projects, inventions, prototypes, releases, and technical knowledge.
- Preserve a searchable archive of published work and innovation.
- Support meaningful discussion without allowing social features to dominate editorial quality.

Freedum must never imply that a work has been peer reviewed, technically validated, or institutionally endorsed unless that process has actually occurred.

## 2. Architectural Style

Freedum will use a **Django modular monolith**.

This means:
- One Django deployment.
- Explicit domain boundaries.
- Each domain owns its models, migrations, services, and administration.
- Cross-domain interactions use clear service interfaces.
- No premature microservices.

## 3. Domain Ownership

| Domain | Responsibility |
|---|---|
| base | Existing authentication identity and legacy discussions |
| profiles | Public contributor identities and professional biographies |
| organizations | Institutions, teams, memberships and verification |
| taxonomy | Editorial divisions, categories and tags |
| publishing | Articles, drafts, revisions, review and publication |
| portfolio | Projects, inventions, milestones, releases and assets |
| community | Comments, reactions, follows and bookmarks |
| moderation | Reports, review queues and enforcement |
| governance | Policies, audit records and editorial controls |
| discovery | Search, feeds and curated collections |
| analytics | Publication and readership reporting |

These are domain boundaries, not a requirement to create every app immediately.

## 4. Existing System Preservation

The existing custom `base.User` model is retained.

The existing `Topic`, `Room`, and `Message` models remain separate discussion functionality. They must not be repurposed as articles or article comments.

Existing migration history and user records must be preserved.

## 5. Taxonomy

Taxonomy is configurable data, not a collection of hardcoded Python enums.

Initial editorial divisions:

1. Ideas & Perspectives
2. Research & Knowledge
3. Engineering & Technology
4. Enterprise & Industry
5. Arts & Culture
6. Society & Development

The taxonomy domain owns:

- EditorialDivision
- Category
- Tag

Categories belong to editorial divisions. Tags are reusable cross-cutting labels.

Referenced taxonomy records should be retired or deactivated rather than destructively deleted.

## 6. Publishing

Articles are first-class domain entities.

An article will eventually contain:
- Title and slug.
- Body.
- Author.
- Editorial category and tags.
- Publication status.
- Publication timestamp.
- Revision history.
- Creation and modification timestamps.

Expected lifecycle:

Draft → In Review → Published → Archived.

Corrections and withdrawals must be explicit editorial operations.

## 7. Projects and Innovation

Projects and inventions are first-class entities.

A project will eventually contain:
- Stable project identifier.
- Title and summary.
- Problem statement.
- Technical description.
- Lead contributor and optional organisation.
- Development stage.
- Visibility policy.
- Publication state.
- Milestones, releases, documentation and assets.

Unpublished or confidential projects must never become publicly accessible by default.

## 8. Security and Governance

- New articles and projects default to non-public states.
- Permissions are enforced server-side.
- Authentication and authorisation remain separate concerns.
- Editorial publication and moderation require explicit permissions.
- Material governance actions should be auditable.
- Published work retains attribution and revision history.
- Research, opinion, commentary and verified findings must be distinguishable.
- Private project assets must not be exposed through predictable public URLs.

## 9. Implementation Sequence

1. Architecture and repository foundation.
2. Taxonomy.
3. Contributor profiles and organisations.
4. Publishing and editorial workflow.
5. Projects and innovation.
6. Community.
7. Moderation and governance.
8. Discovery, analytics and institutional experience.

Every implementation stage must pass relevant Django checks, migration checks and tests before proceeding.

## 10. Non-goals

- No premature microservices.
- No replacement of the existing custom user model without compelling justification.
- No conversion of discussion rooms into articles.
- No hardcoded editorial divisions in application logic.
- No public-by-default project assets.
- No speculative empty Django apps.
- No unsupported claims of peer review or technical verification.
