# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Every task on the Celery beat schedule is one the worker has registered.

A worker discards a task it does not know ("Received unregistered task"), so a scheduled job whose module is missing
from CELERY_IMPORTS never runs, and nothing fails loudly. On production the agent session sweep was one: sessions
never went away, and every one of them read as live.
"""

from celery.beat import ScheduleEntry

from plane.celery import app


def test_every_scheduled_task_is_registered():
    app.loader.import_default_modules()
    missing = sorted({entry["task"] for entry in app.conf.beat_schedule.values()} - set(app.tasks))
    assert missing == [], f"scheduled but not registered in CELERY_IMPORTS: {missing}"


def test_beat_can_build_every_entry():
    """Beat makes a ScheduleEntry of each entry when it starts; a key it does not know stops it (an entry nested in
    another by a merge did, PLANE-318)."""
    for name, entry in app.conf.beat_schedule.items():
        ScheduleEntry(**dict(entry, name=name, app=app))
    names = set(app.conf.beat_schedule)
    assert "check-every-five-minutes-to-unsnooze-intake-issues" in names
    assert "check-every-minute-to-apply-agent-question-deadlines" in names
