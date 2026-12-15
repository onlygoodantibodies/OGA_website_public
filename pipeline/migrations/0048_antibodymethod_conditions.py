from django.db import migrations, models


class Migration(migrations.Migration):
    """Adds a nullable column and nothing else: additive, no default to drop,
    so the code before it can still insert rows (CLAUDE.md, *Falling back to
    an older commit*)."""

    dependencies = [
        ("pipeline", "0047_antibody_never_released"),
    ]

    operations = [
        migrations.AddField(
            model_name="antibodymethod",
            name="conditions",
            field=models.JSONField(blank=True, null=True),
        ),
    ]
