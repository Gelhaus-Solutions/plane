import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("db", "0140_audit_events"),
    ]

    operations = [
        migrations.AlterField(
            model_name="issuerelation",
            name="relation_type",
            field=models.CharField(default="blocked_by", max_length=40, verbose_name="Issue Relation Type"),
        ),
        migrations.CreateModel(
            name="IssueRelationType",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="Created At")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="Last Modified At")),
                ("deleted_at", models.DateTimeField(blank=True, null=True, verbose_name="Deleted At")),
                (
                    "id",
                    models.UUIDField(
                        db_index=True,
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                        unique=True,
                    ),
                ),
                ("key", models.CharField(max_length=40)),
                ("inverse_key", models.CharField(max_length=40)),
                ("name", models.CharField(max_length=255)),
                ("inverse_name", models.CharField(max_length=255)),
                ("is_symmetric", models.BooleanField(default=False)),
                ("is_builtin", models.BooleanField(default=False)),
                ("color", models.CharField(blank=True, max_length=255)),
                ("description", models.TextField(blank=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="%(class)s_created_by",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="Created By",
                    ),
                ),
                (
                    "updated_by",
                    models.ForeignKey(
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="%(class)s_updated_by",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="Last Modified By",
                    ),
                ),
                (
                    "workspace",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="relation_types",
                        to="db.workspace",
                    ),
                ),
            ],
            options={
                "verbose_name": "Issue Relation Type",
                "verbose_name_plural": "Issue Relation Types",
                "db_table": "issue_relation_types",
                "ordering": ("created_at",),
                "constraints": [
                    models.UniqueConstraint(
                        condition=models.Q(("deleted_at__isnull", True)),
                        fields=("workspace", "key"),
                        name="relation_type_unique_key_when_deleted_at_null",
                    )
                ],
            },
        ),
    ]
