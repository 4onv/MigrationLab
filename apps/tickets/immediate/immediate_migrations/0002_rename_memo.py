from django.db import migrations


class Migration(migrations.Migration):
    """Unsafe while the old version still runs: the column it reads disappears at once."""

    dependencies = [("tickets", "0001_initial")]
    operations = [migrations.RenameField("ticket", "memo", "internal_memo")]
