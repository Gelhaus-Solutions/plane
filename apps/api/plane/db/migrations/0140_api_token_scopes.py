import django.contrib.postgres.fields
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('db', '0139_merge_upstream_preview'),
    ]

    operations = [
        migrations.AlterField(
            model_name='apitoken',
            name='access',
            field=models.CharField(choices=[('read', 'Read'), ('comment', 'Comment'), ('write', 'Write')], default='write', max_length=10),
        ),
        migrations.AddField(
            model_name='apitoken',
            name='can_close_others',
            field=models.BooleanField(default=True),
        ),
        migrations.AddField(
            model_name='apitoken',
            name='can_delete',
            field=models.BooleanField(default=True),
        ),
        migrations.AddField(
            model_name='apitoken',
            name='derived_from',
            field=models.ForeignKey(blank=True, editable=False, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='derived_tokens', to='db.apitoken'),
        ),
        migrations.AddField(
            model_name='apitoken',
            name='project_ids',
            field=django.contrib.postgres.fields.ArrayField(base_field=models.UUIDField(), blank=True, default=list, size=None),
        ),
    ]
