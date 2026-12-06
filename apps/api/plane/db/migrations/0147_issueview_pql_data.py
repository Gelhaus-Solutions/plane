import logging

from django.db import migrations

from plane.utils.pql.rich_filters import RichFilterError, view_query_to_pql

logger = logging.getLogger("plane.api.filters.migration")


def fill_pql(apps, schema_editor):
    """Write the PQL of every view that has chips or old filters and no PQL yet."""
    IssueView = apps.get_model("db", "IssueView")
    views = IssueView.objects.filter(pql="").exclude(rich_filters={}, filters={})
    changed = []
    for view in views.iterator(chunk_size=500):
        try:
            view.pql = view_query_to_pql(view.rich_filters, view.filters)
        except RichFilterError as error:
            logger.warning("View %s keeps no PQL: %s", view.id, error)
            continue
        if view.pql:
            changed.append(view)
    IssueView.objects.bulk_update(changed, ["pql"], batch_size=500)
    logger.info("PQL written for %s views", len(changed))


class Migration(migrations.Migration):
    dependencies = [
        ("db", "0146_issueview_pql"),
    ]

    operations = [
        migrations.RunPython(fill_pql, migrations.RunPython.noop),
    ]
