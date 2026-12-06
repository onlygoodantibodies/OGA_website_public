"""`Antibody.never_released`: a product tested before release that the supplier
never put on sale (owner, 6 Dec 2026).

One `AddField`, additive, nothing else. Every existing antibody starts at
False, which is what it was. `db_default=False` for the reason 0035 gives: a
rollback past this migration leaves the column out of every INSERT, and
without a database default PostgreSQL would refuse every new antibody.
"""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("pipeline", "0046_wb_blind_reads"),
    ]

    operations = [
        migrations.AddField(
            model_name="antibody",
            name="never_released",
            field=models.BooleanField(
                db_default=False,
                default=False,
                help_text="Tested before release; the supplier never put it "
                          "on sale",
            ),
        ),
    ]
