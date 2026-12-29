from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from taxonomy.models import EditorialDivision, Category, Tag
from profiles.models import Profile
from organizations.models import Organization, Membership
from organizations.services import (
    create_organization,
    invite_member,
    activate_membership,
)
from publishing.models import Article, EditorialAssignment
from publishing.services import (
    create_article,
    assign_editorial_assignment,
)
from portfolio.models import Project
from portfolio.services import create_project


DEMO_USERS = {
    "founder": {
        "email": "founder@example.test",
        "username": "demo-founder",
        "name": "Freedum Demo Founder",
        "display_name": "Demo Founder",
        "headline": "Publishing and Innovation",
    },
    "editor": {
        "email": "editor@example.test",
        "username": "demo-editor",
        "name": "Freedum Demo Editor",
        "display_name": "Demo Editor",
        "headline": "Engineering & Technology Editor",
    },
    "reviewer": {
        "email": "reviewer@example.test",
        "username": "demo-reviewer",
        "name": "Freedum Demo Reviewer",
        "display_name": "Demo Reviewer",
        "headline": "Technical Reviewer",
    },
    "contributor": {
        "email": "contributor@example.test",
        "username": "demo-contributor",
        "name": "Freedum Demo Contributor",
        "display_name": "Demo Contributor",
        "headline": "Research Contributor",
    },
    "inventor": {
        "email": "inventor@example.test",
        "username": "demo-inventor",
        "name": "Freedum Demo Inventor",
        "display_name": "Demo Inventor",
        "headline": "Independent Inventor and Developer",
    },
}


class Command(BaseCommand):
    help = (
        "Create repeatable demonstration accounts, organization, "
        "draft articles and a private solo-inventor project."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--admin-email",
            help=(
                "Existing active Freedum superuser email. "
                "Used to create editorial assignments."
            ),
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Run the seed inside a transaction and roll back all changes.",
        )

    def handle(self, *args, **options):
        self.dry_run = options["dry_run"]
        self.created = []
        self.existing = []
        self.warnings = []

        with transaction.atomic():
            users, profiles = self.seed_accounts()

            engineering = self.require_division("engineering-technology")
            ideas = self.require_division("ideas-perspectives")

            engineering_category = self.require_category(
                engineering,
                "invention-innovation",
            )
            ideas_category = self.require_category(
                ideas,
                "philosophy-critical-thinking",
            )

            tags = self.require_tags(
                [
                    "innovation",
                    "software-engineering",
                    "technology",
                    "research",
                ]
            )

            organization = self.seed_organization(
                founder=users["founder"],
                members=[
                    users["editor"],
                    users["reviewer"],
                    users["contributor"],
                    users["inventor"],
                ],
            )

            self.seed_solo_project(
                actor=users["inventor"],
                profile=profiles["inventor"],
                division=engineering,
            )

            self.seed_articles(
                users=users,
                profiles=profiles,
                organization=organization,
                engineering=engineering,
                engineering_category=engineering_category,
                ideas=ideas,
                ideas_category=ideas_category,
                tags=tags,
            )

            if options["admin_email"]:
                admin = self.get_platform_admin(options["admin_email"])
                self.seed_editorial_assignments(
                    admin=admin,
                    editor_profile=profiles["editor"],
                    reviewer_profile=profiles["reviewer"],
                    division=engineering,
                )
            else:
                self.warnings.append(
                    "Editorial assignments skipped: provide --admin-email "
                    "to use an existing active superuser."
                )

            if self.dry_run:
                transaction.set_rollback(True)

        self.stdout.write("")
        heading = (
            "DRY RUN COMPLETE u2014 all database changes rolled back"
            if self.dry_run
            else "DEMO SEED COMPLETE"
        )
        self.stdout.write(self.style.SUCCESS(heading))

        if self.created:
            self.stdout.write("\nCreated:")
            for item in self.created:
                self.stdout.write(f"  + {item}")

        if self.existing:
            self.stdout.write("\nAlready present:")
            for item in self.existing:
                self.stdout.write(f"  = {item}")

        if self.warnings:
            self.stdout.write("\nWarnings:")
            for warning in self.warnings:
                self.stdout.write(self.style.WARNING(f"  ! {warning}"))

    # ---------------------------------------------------------
    # Accounts and profiles
    # ---------------------------------------------------------

    def seed_accounts(self):
        User = get_user_model()
        users = {}
        profiles = {}

        for key, data in DEMO_USERS.items():
            email = data["email"]
            username = data["username"]

            user = User.objects.filter(email__iexact=email).first()

            if user is not None:
                if user.username != username:
                    raise CommandError(
                        f"{email} already belongs to a non-demo account. "
                        "The seed will not repurpose it."
                    )

                self.existing.append(f"Account {email}")
            else:
                username_owner = User.objects.filter(username=username).first()

                if username_owner is not None:
                    raise CommandError(
                        f"Username {username!r} is already occupied by "
                        "another account."
                    )

                user = User.objects.create_user(
                    username=username,
                    email=email,
                    password=None,
                    name=data["name"],
                )

                self.created.append(f"Account {email}")

            if user.is_superuser:
                raise CommandError(
                    f"Demo account {email} unexpectedly has superuser "
                    "privileges. Resolve this manually before seeding."
                )

            profile, profile_created = Profile.objects.get_or_create(
                user=user,
                defaults={
                    "display_name": data["display_name"],
                    "headline": data["headline"],
                    "biography": (
                        "Demonstration profile for testing Freedum's "
                        "publishing and innovation features."
                    ),
                    "is_public": False,
                },
            )

            if profile_created:
                self.created.append(f"Profile for {email}")
            else:
                self.existing.append(f"Profile for {email}")

            users[key] = user
            profiles[key] = profile

        return users, profiles

    # ---------------------------------------------------------
    # Taxonomy lookup
    # ---------------------------------------------------------

    def require_division(self, slug):
        division = EditorialDivision.objects.filter(
            slug=slug,
            is_active=True,
        ).first()

        if division is None:
            raise CommandError(
                f"Required active editorial division {slug!r} was not found. "
                "Run the taxonomy migrations first."
            )

        return division

    def require_category(self, division, slug):
        category = Category.objects.filter(
            division=division,
            slug=slug,
            is_active=True,
        ).first()

        if category is None:
            raise CommandError(
                f"Required category {slug!r} was not found in " f"{division.name!r}."
            )

        return category

    def require_tags(self, slugs):
        found = {
            tag.slug: tag
            for tag in Tag.objects.filter(
                slug__in=slugs,
                is_active=True,
            )
        }

        missing = set(slugs) - set(found)

        if missing:
            raise CommandError(
                "Required active tags are missing: " + ", ".join(sorted(missing))
            )

        return tuple(found[slug] for slug in slugs)

    # ---------------------------------------------------------
    # Organization and memberships
    # ---------------------------------------------------------

    def seed_organization(self, *, founder, members):
        slug = "demo-research-innovation-collective"

        organization = Organization.objects.filter(slug=slug).first()

        if organization is None:
            organization = create_organization(
                created_by=founder,
                name="Freedum Research & Innovation Collective",
                slug=slug,
                organization_type=Organization.OrganizationType.ENGINEERING_TEAM,
                description=(
                    "A demonstration organization for testing "
                    "Freedum's organizational membership and "
                    "publishing workflows."
                ),
                location="Kampala, Uganda",
            )
            self.created.append(f"Organization {organization.name}")
        else:
            if organization.created_by_id != founder.pk:
                raise CommandError(
                    f"Organization slug {slug!r} already belongs to "
                    "another account. The seed will not take it over."
                )

            self.existing.append(f"Organization {organization.name}")

        for user in members:
            membership = Membership.objects.filter(
                organization=organization,
                user=user,
            ).first()

            if membership is None:
                membership = invite_member(
                    organization=organization,
                    actor=founder,
                    user=user,
                )
                self.created.append(f"Membership invitation for {user.email}")

            elif membership.status == Membership.Status.REMOVED:
                membership = invite_member(
                    organization=organization,
                    actor=founder,
                    user=user,
                )
                self.created.append(f"Renewed membership invitation for {user.email}")

            elif membership.status == Membership.Status.SUSPENDED:
                raise CommandError(
                    f"Demo membership for {user.email} is suspended. "
                    "The seed will not silently reactivate it."
                )

            elif membership.status == Membership.Status.ACTIVE:
                self.existing.append(f"Active organization membership for {user.email}")
                continue

            if membership.status == Membership.Status.PENDING:
                activate_membership(
                    organization=organization,
                    actor=founder,
                    user=user,
                )
                self.created.append(
                    f"Activated organization membership for {user.email}"
                )

        return organization

    # ---------------------------------------------------------
    # Solo-inventor portfolio
    # ---------------------------------------------------------

    def seed_solo_project(self, *, actor, profile, division):
        slug = "demo-modular-enterprise-systems"

        project = Project.objects.filter(slug=slug).first()

        if project is not None:
            if project.creator_id != profile.pk:
                raise CommandError(
                    f"Project slug {slug!r} already belongs to another "
                    "creator. The seed will not modify it."
                )

            self.existing.append(f"Solo project {project.title}")
            return project

        project = create_project(
            actor=actor,
            title="Modular Enterprise Systems Demonstrator",
            slug=slug,
            division=division,
            summary=(
                "A demonstration of independent software invention "
                "and systems engineering."
            ),
            description=(
                "This private demonstration project represents the work "
                "of an independent inventor and developer. It exists to "
                "exercise project ownership, project visibility, and "
                "portfolio management without requiring an organization."
            ),
        )

        self.created.append(f"Private solo project {project.title}")
        return project

    # ---------------------------------------------------------
    # Draft articles
    # ---------------------------------------------------------

    def seed_articles(
        self,
        *,
        users,
        profiles,
        organization,
        engineering,
        engineering_category,
        ideas,
        ideas_category,
        tags,
    ):
        article_specs = [
            {
                "slug": "demo-building-modular-enterprise-systems",
                "title": "Building Modular Enterprise Systems",
                "summary": (
                    "A demonstration article about software architecture "
                    "and modular enterprise applications."
                ),
                "body": (
                    "This is demonstration content for Freedum's publishing "
                    "workflow.\n\n"
                    "It explores modular architecture, maintainability, "
                    "accounting workflows, and the importance of designing "
                    "software around coherent business capabilities.\n\n"
                    "The article is intentionally a draft. It has not "
                    "passed editorial review or been published."
                ),
                "author": profiles["inventor"],
                "actor": users["inventor"],
                "division": engineering,
                "category": engineering_category,
                "organization": None,
            },
            {
                "slug": "demo-research-and-responsible-innovation",
                "title": "Research and Responsible Innovation",
                "summary": (
                    "A demonstration of organizational research publishing "
                    "and editorial attribution."
                ),
                "body": (
                    "This demonstration article represents content "
                    "attributed to an active member of a publishing "
                    "organization.\n\n"
                    "It provides a test record for organizational "
                    "authorship, article classification, and editorial "
                    "workflow permissions.\n\n"
                    "The article remains a draft until it is deliberately "
                    "submitted for review."
                ),
                "author": profiles["contributor"],
                "actor": users["founder"],
                "division": ideas,
                "category": ideas_category,
                "organization": organization,
            },
        ]

        for spec in article_specs:
            existing = Article.objects.filter(slug=spec["slug"]).first()

            if existing is not None:
                if existing.author_id != spec[
                    "author"
                ].pk or existing.organization_id != getattr(
                    spec["organization"], "pk", None
                ):
                    raise CommandError(
                        f"Article slug {spec['slug']!r} already belongs "
                        "to different content. The seed will not modify it."
                    )

                self.existing.append(f"Article {existing.title}")
                continue

            article, revision = create_article(
                actor=spec["actor"],
                author=spec["author"],
                division=spec["division"],
                category=spec["category"],
                title=spec["title"],
                slug=spec["slug"],
                summary=spec["summary"],
                body=spec["body"],
                organization=spec["organization"],
                tags=tags,
                change_summary="Initial demonstration article.",
            )

            self.created.append(f"Draft article {article.title}")

    # ---------------------------------------------------------
    # Optional editorial assignments
    # ---------------------------------------------------------

    def get_platform_admin(self, email):
        User = get_user_model()

        admin = User.objects.filter(
            email__iexact=email,
            is_active=True,
            is_superuser=True,
        ).first()

        if admin is None:
            raise CommandError(
                f"No active superuser exists for {email!r}. "
                "Create or identify a platform administrator first. "
                "The seed never creates one."
            )

        return admin

    def editorial_role_value(self, candidates):
        field = EditorialAssignment._meta.get_field("role")

        for value, label in field.choices:
            normalized_value = str(value).lower().replace("-", "_")
            normalized_label = str(label).lower().replace("-", "_")

            if normalized_value in candidates or normalized_label in candidates:
                return value

        raise CommandError(
            "Could not identify the required editorial role from "
            "EditorialAssignment.role choices. Inspect the model choices "
            "before seeding editorial assignments."
        )

    def seed_editorial_assignments(
        self,
        *,
        admin,
        editor_profile,
        reviewer_profile,
        division,
    ):
        editor_role = self.editorial_role_value(
            {
                "division_editor",
                "editor",
            }
        )
        reviewer_role = self.editorial_role_value(
            {
                "reviewer",
            }
        )

        assignments = [
            (editor_profile, editor_role, "division editor"),
            (reviewer_profile, reviewer_role, "reviewer"),
        ]

        for profile, role, label in assignments:
            exists = EditorialAssignment.objects.filter(
                profile=profile,
                division=division,
                role=role,
            ).exists()

            if exists:
                self.existing.append(f"Editorial assignment for {profile.display_name}")
                continue

            assign_editorial_assignment(
                actor=admin,
                profile=profile,
                division=division,
                role=role,
            )

            self.created.append(
                f"{profile.display_name} appointed as {label} " f"in {division.name}"
            )
