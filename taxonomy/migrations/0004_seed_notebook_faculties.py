
from django.utils.text import slugify
from django.db import migrations, models


FACULTIES = [
    ("Computing and Informatics", "Computing, programming, computer systems and informatics."),
    ("Information Technology", "IT infrastructure, administration and digital systems."),
    ("Software Engineering", "Software architecture, development and engineering practices."),
    ("Computer Science", "Algorithms, computation, programming theory and computer science."),
    ("Engineering", "General engineering principles and interdisciplinary engineering."),
    ("Electrical and Electronic Engineering", "Electrical systems, circuits and electronics."),
    ("Mechanical Engineering", "Mechanics, machines, materials and mechanical systems."),
    ("Civil and Environmental Engineering", "Civil infrastructure, construction and environmental engineering."),
    ("Telecommunications Engineering", "Communication systems, RF and telecommunications."),
    ("Industrial Engineering", "Manufacturing, operations, optimisation and industrial systems."),
    ("Mathematics and Statistics", "Pure mathematics, applied mathematics and statistics."),
    ("Physics", "Classical physics, modern physics and applied physics."),
    ("Chemistry", "Organic, inorganic, analytical and physical chemistry."),
    ("Biological Sciences", "Biology, genetics, microbiology and life sciences."),
    ("Environmental Sciences", "Ecology, conservation, climate and environmental studies."),
    ("Medicine", "Medical science, clinical practice and medical research."),
    ("Nursing and Midwifery", "Nursing practice, midwifery and patient care."),
    ("Pharmacy", "Pharmaceutical science, medicines and pharmacology."),
    ("Public Health", "Population health, epidemiology and health policy."),
    ("Health Sciences", "Allied health, biomedical science and health research."),
    ("Accounting and Finance", "Accounting, auditing, taxation, finance and financial reporting."),
    ("Economics", "Economic theory, development, policy and applied economics."),
    ("Business Administration", "Management, strategy, organisational administration and operations."),
    ("Entrepreneurship and Innovation", "Venture creation, innovation and enterprise development."),
    ("Law", "Legal systems, jurisprudence and legal practice."),
    ("Governance and Public Administration", "Public institutions, administration and governance."),
    ("Political Science", "Political systems, international relations and political theory."),
    ("Social Sciences", "Society, social structures and human behaviour."),
    ("Psychology", "Cognitive, behavioural and applied psychology."),
    ("Education", "Teaching, learning, curriculum and educational research."),
    ("Humanities", "Human culture, intellectual history and humanistic studies."),
    ("Languages and Linguistics", "Languages, linguistics, translation and communication."),
    ("Literature and Literary Studies", "Literature, criticism, creative writing and textual studies."),
    ("Philosophy and Ethics", "Philosophy, logic, reasoning and ethics."),
    ("Fine Arts and Design", "Visual arts, graphic design and creative practice."),
    ("Music and Performing Arts", "Music, theatre, dance and performance."),
    ("Architecture and Planning", "Architecture, urban planning and the built environment."),
    ("Agriculture and Veterinary Sciences", "Agriculture, animal science and veterinary studies."),
    ("Food Science and Technology", "Food production, food safety and food technology."),
    ("Interdisciplinary Studies", "Subjects crossing multiple academic faculties."),
]


def seed_faculties(apps, schema_editor):
    Faculty = apps.get_model("taxonomy", "NotebookFaculty")
    database = schema_editor.connection.alias

    for order, (name, description) in enumerate(FACULTIES, start=1):
        Faculty.objects.using(database).get_or_create(
            slug=slugify(name),
            defaults={
                "name": name,
                "description": description,
                "display_order": order,
                "is_active": True,
            },
        )


class Migration(migrations.Migration):

    dependencies = [
        ("taxonomy", "0003_seed_initial_categories_and_tags"),
    ]

    operations = [
        migrations.CreateModel(
            name="NotebookFaculty",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("name", models.CharField(max_length=150, unique=True)),
                ("slug", models.SlugField(max_length=170, unique=True)),
                ("description", models.TextField(blank=True)),
                (
                    "display_order",
                    models.PositiveSmallIntegerField(default=0),
                ),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "ordering": ["display_order", "name"],
                "indexes": [
                    models.Index(
                        fields=["is_active", "display_order"],
                        name="nb_fac_active_order_idx",
                    ),
                ],
            },
        ),
        migrations.RunPython(
            seed_faculties,
            migrations.RunPython.noop,
        ),
    ]
