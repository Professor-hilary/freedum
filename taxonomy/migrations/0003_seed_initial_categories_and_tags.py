
from django.db import migrations


CATEGORIES = [
    # Ideas & Perspectives
    ("ideas-perspectives", "Philosophy & Critical Thinking", "philosophy-critical-thinking", 1),
    ("ideas-perspectives", "Politics & Public Affairs", "politics-public-affairs", 2),
    ("ideas-perspectives", "Ethics & Society", "ethics-society", 3),
    ("ideas-perspectives", "Commentary & Opinion", "commentary-opinion", 4),

    # Research & Knowledge
    ("research-knowledge", "Scientific Research", "scientific-research", 1),
    ("research-knowledge", "Education & Learning", "education-learning", 2),
    ("research-knowledge", "Mathematics & Statistics", "mathematics-statistics", 3),
    ("research-knowledge", "Research Methods", "research-methods", 4),

    # Engineering & Technology
    ("engineering-technology", "Software & Computing", "software-computing", 1),
    ("engineering-technology", "Electrical & Electronics", "electrical-electronics", 2),
    ("engineering-technology", "Mechanical Engineering", "mechanical-engineering", 3),
    ("engineering-technology", "Invention & Innovation", "invention-innovation", 4),

    # Enterprise & Industry
    ("enterprise-industry", "Finance & Investment", "finance-investment", 1),
    ("enterprise-industry", "Economics & Markets", "economics-markets", 2),
    ("enterprise-industry", "Business & Management", "business-management", 3),
    ("enterprise-industry", "Entrepreneurship", "entrepreneurship", 4),
    ("enterprise-industry", "Accounting & Financial Reporting", "accounting-financial-reporting", 5),
    ("enterprise-industry", "Risk Management", "risk-management", 6),
    ("enterprise-industry", "Trade & Industry", "trade-industry", 7),

    # Arts & Culture
    ("arts-culture", "Literature & Writing", "literature-writing", 1),
    ("arts-culture", "Visual Arts & Design", "visual-arts-design", 2),
    ("arts-culture", "Music & Performance", "music-performance", 3),
    ("arts-culture", "History & Heritage", "history-heritage", 4),

    # Society & Development
    ("society-development", "Public Policy", "public-policy", 1),
    ("society-development", "Law & Institutions", "law-institutions", 2),
    ("society-development", "Social Development", "social-development", 3),
    ("society-development", "Environment & Sustainability", "environment-sustainability", 4),
]


TAGS = [
    ("Accounting", "accounting"),
    ("Artificial Intelligence", "artificial-intelligence"),
    ("Banking", "banking"),
    ("Business Strategy", "business-strategy"),
    ("Capital Markets", "capital-markets"),
    ("Corporate Finance", "corporate-finance"),
    ("Credit Risk", "credit-risk"),
    ("Derivatives", "derivatives"),
    ("Digital Technology", "digital-technology"),
    ("Economics", "economics"),
    ("Entrepreneurship", "entrepreneurship"),
    ("Financial Markets", "financial-markets"),
    ("Financial Regulation", "financial-regulation"),
    ("Financial Reporting", "financial-reporting"),
    ("Financial Risk", "financial-risk"),
    ("Innovation", "innovation"),
    ("Investment Management", "investment-management"),
    ("Investing", "investing"),
    ("Management", "management"),
    ("Mathematics", "mathematics"),
    ("Portfolio Management", "portfolio-management"),
    ("Research", "research"),
    ("Risk Management", "risk-management"),
    ("Science", "science"),
    ("Software Engineering", "software-engineering"),
    ("Technology", "technology"),
]


def seed_taxonomy(apps, schema_editor):
    Division = apps.get_model("taxonomy", "EditorialDivision")
    Category = apps.get_model("taxonomy", "Category")
    Tag = apps.get_model("taxonomy", "Tag")

    database = schema_editor.connection.alias

    for division_slug, name, slug, order in CATEGORIES:
        division = Division.objects.using(database).get(
            slug=division_slug,
        )

        Category.objects.using(database).get_or_create(
            division=division,
            slug=slug,
            defaults={
                "name": name,
                "display_order": order,
                "is_active": True,
            },
        )

    for name, slug in TAGS:
        Tag.objects.using(database).get_or_create(
            slug=slug,
            defaults={
                "name": name,
                "is_active": True,
            },
        )


class Migration(migrations.Migration):
    dependencies = [
        ("taxonomy", "0002_seed_editorial_divisions"),
    ]

    operations = [
        migrations.RunPython(
            seed_taxonomy,
            migrations.RunPython.noop,
        ),
    ]
