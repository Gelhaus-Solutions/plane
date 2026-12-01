import uuid
from django.db import migrations, models

# The database keeps the log append-only: no update, and no delete of a row younger than the retention (Q8)
GUARD = """
CREATE OR REPLACE FUNCTION audit_events_append_only() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' AND OLD.created_at < now() - interval '365 days' THEN
        RETURN OLD;
    END IF;
    RAISE EXCEPTION 'audit_events is append-only';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER audit_events_append_only
BEFORE UPDATE OR DELETE ON audit_events
FOR EACH ROW EXECUTE FUNCTION audit_events_append_only();
"""

UNGUARD = """
DROP TRIGGER IF EXISTS audit_events_append_only ON audit_events;
DROP FUNCTION IF EXISTS audit_events_append_only();
"""


class Migration(migrations.Migration):

    dependencies = [
        ('db', '0139_merge_upstream_preview'),
    ]

    operations = [
        migrations.CreateModel(
            name='AuditEvent',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('workspace_id', models.UUIDField(blank=True, null=True)),
                ('actor_id', models.UUIDField(blank=True, null=True)),
                ('actor_kind', models.CharField(choices=[('human', 'Human'), ('bot', 'Bot'), ('system', 'System')], max_length=8)),
                ('actor_label', models.CharField(blank=True, max_length=255)),
                ('agent_session_id', models.UUIDField(blank=True, null=True)),
                ('action', models.CharField(max_length=64)),
                ('target_type', models.CharField(blank=True, max_length=64)),
                ('target_id', models.CharField(blank=True, max_length=64)),
                ('target_label', models.CharField(blank=True, max_length=255)),
                ('before', models.JSONField(blank=True, null=True)),
                ('after', models.JSONField(blank=True, null=True)),
                ('ip', models.GenericIPAddressField(blank=True, null=True)),
                ('user_agent', models.TextField(blank=True)),
            ],
            options={
                'verbose_name': 'Audit Event',
                'verbose_name_plural': 'Audit Events',
                'db_table': 'audit_events',
                'ordering': ('-created_at',),
                'indexes': [models.Index(fields=['workspace_id', '-created_at'], name='audit_event_workspace_idx'), models.Index(fields=['action', '-created_at'], name='audit_event_action_idx'), models.Index(fields=['created_at'], name='audit_event_created_idx')],
            },
        ),
        migrations.RunSQL(GUARD, UNGUARD),
    ]
