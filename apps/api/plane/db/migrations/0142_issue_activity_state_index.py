# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.contrib.postgres.operations import AddIndexConcurrently
from django.db import migrations, models


class Migration(migrations.Migration):
    # built without locking writes to issue_activities, which agents add to all the time. A failed build leaves an
    # INVALID index; before retrying, run DROP INDEX CONCURRENTLY IF EXISTS issue_activity_state_idx;
    atomic = False

    dependencies = [
        ("db", "0141_webhook_sequences"),
    ]

    operations = [
        AddIndexConcurrently(
            model_name="issueactivity",
            index=models.Index(
                condition=models.Q(("deleted_at__isnull", True), ("field", "state")),
                fields=["issue", "-created_at"],
                name="issue_activity_state_idx",
            ),
        ),
    ]
