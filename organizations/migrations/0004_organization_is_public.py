from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("organizations", "0003_organizationverificationevent"),
    ]

    operations = [
        migrations.AddField(
            model_name="organization",
            name="is_public",
            field=models.BooleanField(
                default=False,
                help_text="Allow this organization to appear in Freedum's public directory.",
            ),
        ),
    ]
