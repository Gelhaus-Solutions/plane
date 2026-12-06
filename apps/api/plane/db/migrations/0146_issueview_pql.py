from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("db", "0140_audit_events"),
    ]

    operations = [
        migrations.AddField(
            model_name="issueview",
            name="pql",
            field=models.TextField(blank=True, default=""),
        ),
    ]
