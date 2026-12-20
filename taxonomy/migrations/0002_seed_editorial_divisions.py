from django.db import migrations


DIVISIONS = [
    {
        "name": "Ideas & Perspectives",
        "slug": "ideas-perspectives",
        "description": "Essays, arguments, commentary and intellectual perspectives.",
        "display_order": 1,
    },
    {
        "name": "Research & Knowledge",
        "slug": "research-knowledge",
        "description": "Research, scientific knowledge, discoveries and education.",
        "display_order": 2,
    },
    {
        "name": "Engineering & Technology",
        "slug": "engineering-technology",
        "description": "Engineering, computing, technology and invention.",
        "display_order": 3,
    },
    {
        "name": "Enterprise & Industry",
        "slug": "enterprise-industry",
        "description": "Business, entrepreneurship, economics and industry.",
        "display_order": 4,
    },
    {
        "name": "Arts & Culture",
        "slug": "arts-culture",
        "description": "Literature, visual arts, music and cultural expression.",
        "display_order": 5,
    },
    {
        "name": "Society & Development",
        "slug": "society-development",
        "description": "Society, institutions, public policy and human development.",
        "display_order": 6,
    },
]


def seed_editorial_divisions(apps, schema_editor):
    EditorialDivision = apps.get_model("taxonomy", "EditorialDivision")
    database = schema_editor.connection.alias

    for division in DIVISIONS:
        EditorialDivision.objects.using(database).get_or_create(
            slug=division["slug"],
            defaults={
                "name": division["name"],
                "description": division["description"],
                "display_order": division["display_order"],
                "is_active": True,
            },
        )


class Migration(migrations.Migration):

    dependencies = [
        ("taxonomy", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(
            seed_editorial_divisions,
            migrations.RunPython.noop,
        ),
    ]
