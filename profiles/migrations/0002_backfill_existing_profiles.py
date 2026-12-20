from django.db import migrations


def create_existing_profiles(apps, schema_editor):
    User = apps.get_model("base", "User")
    Profile = apps.get_model("profiles", "Profile")

    database = schema_editor.connection.alias

    users = User.objects.using(database).all().iterator()

    for user in users:
        display_name = (user.name or "").strip() or user.username

        Profile.objects.using(database).get_or_create(
            user_id=user.pk,
            defaults={
                "display_name": display_name,
                "biography": user.bio or "",
                "is_public": False,
            },
        )


class Migration(migrations.Migration):

    dependencies = [
        ("profiles", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(
            create_existing_profiles,
            migrations.RunPython.noop,
        ),
    ]
