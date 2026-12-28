from django.db import migrations


class Migration(migrations.Migration):
    """Changes Django's state only. The staged plan's SQL changes the table."""

    dependencies = [("tickets", "0001_initial")]
    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[migrations.RenameField("ticket", "memo", "internal_memo")],
            database_operations=[],
        ),
    ]
