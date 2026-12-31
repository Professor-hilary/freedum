from django.db import migrations, models
import django.db.models.deletion
import base.models


def assign_legacy_topics_to_interdisciplinary(apps, schema_editor):
    Topic = apps.get_model("base", "Topic")
    Faculty = apps.get_model("taxonomy", "NotebookFaculty")
    database = schema_editor.connection.alias

    faculty = Faculty.objects.using(database).get(
        slug="interdisciplinary-studies"
    )

    Topic.objects.using(database).filter(
        faculty__isnull=True
    ).update(faculty_id=faculty.pk)


class Migration(migrations.Migration):

    dependencies = [
        ("base", "0005_alter_user_avatar"),
        ("taxonomy", "0004_seed_notebook_faculties"),
    ]

    operations = [
        migrations.AddField(
            model_name="topic",
            name="faculty",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="topics",
                to="taxonomy.notebookfaculty",
            ),
        ),
        migrations.RunPython(
            assign_legacy_topics_to_interdisciplinary,
            migrations.RunPython.noop,
        ),
        migrations.AlterField(
            model_name="topic",
            name="faculty",
            field=models.ForeignKey(
                default=base.models.get_default_notebook_faculty,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="topics",
                to="taxonomy.notebookfaculty",
            ),
        ),
    ]
