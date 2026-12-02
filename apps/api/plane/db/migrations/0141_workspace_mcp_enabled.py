from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("db", "0139_merge_upstream_preview"),
    ]

    operations = [
        migrations.AddField(
            model_name="workspace",
            name="mcp_enabled",
            field=models.BooleanField(default=True),
        ),
    ]
