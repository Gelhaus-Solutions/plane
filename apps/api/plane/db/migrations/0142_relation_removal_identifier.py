# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Removing a relation wrote, on the other item, an entry whose ``old_identifier`` was that item itself instead of
the one the removal was made from. What reads history checks the identifier before it shows the key, so the stored
entries get the right one, from the entry written beside them."""

from collections import defaultdict

from django.db import migrations
from django.db.models import F


def name_the_other_item(apps, schema_editor):
    IssueActivity = apps.get_model("db", "IssueActivity")
    Issue = apps.get_model("db", "Issue")
    # _base_manager: soft-deleted rows too
    removals = IssueActivity._base_manager.filter(
        verb="deleted", comment__startswith="deleted ", comment__endswith=" relation"
    )
    # No relation joins an item to itself, so these are the wrong ones
    wrong = list(removals.filter(old_identifier=F("issue_id")))
    if not wrong:
        return

    beside = defaultdict(set)
    pairs = removals.filter(old_identifier__in={row.issue_id for row in wrong}).exclude(old_identifier=F("issue_id"))
    for row in pairs.iterator():
        beside[(row.epoch, row.actor_id, row.comment, row.old_identifier)].add(row.issue_id)

    repaired = []
    for row in wrong:
        others = beside.get((row.epoch, row.actor_id, row.comment, row.issue_id), set())
        if len(others) > 1:
            # Several removed in the same second: the entry's key says which
            items = Issue._base_manager.filter(pk__in=others).select_related("project")
            others = {item.id for item in items if f"{item.project.identifier}-{item.sequence_id}" == row.old_value}
        if len(others) == 1:
            row.old_identifier = next(iter(others))
            repaired.append(row)
    IssueActivity._base_manager.bulk_update(repaired, ["old_identifier"], batch_size=500)


class Migration(migrations.Migration):
    dependencies = [("db", "0141_webhook_sequences")]

    operations = [migrations.RunPython(name_the_other_item, migrations.RunPython.noop)]
