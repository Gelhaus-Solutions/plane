from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('db', '0140_audit_events'),
    ]

    operations = [
        migrations.AddField(
            model_name='projectissuetype',
            name='creation_rules',
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
