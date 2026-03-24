from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("aiops", "0002_useraiassistantsetting_debug_logging_enabled"),
    ]

    operations = [
        migrations.AddField(
            model_name="useraiassistantsetting",
            name="skip_confirmation_enabled",
            field=models.BooleanField(default=False),
        ),
    ]
