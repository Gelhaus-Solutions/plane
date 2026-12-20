# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Removing a relation leaves an entry on both items, each naming the other one: a reader who may not open the named
item gets neither the entry nor its key."""

import json
from importlib import import_module

import pytest
from django.apps import apps
from django.utils import timezone
from rest_framework import status

from plane.bgtasks.issue_activities_task import delete_issue_relation_activity
from plane.db.models import IssueActivity
from plane.tests.contract.app.test_relation_visibility_app import BASE, World

pytestmark = pytest.mark.contract

HISTORY_URL = "/api/workspaces/{slug}/projects/{project_id}/issues/{issue_id}/history/?activity_type=issue-property"


@pytest.fixture
def world(db, workspace, create_user):
    return World(workspace, create_user)


def remove(world, item, related, epoch=None):
    """The entries removing the relation from ``item``'s side leaves, written as the activity task writes them."""
    rows = []
    delete_issue_relation_activity(
        requested_data=json.dumps({"relation_type": "relates_to", "related_issue": str(related.id)}),
        current_instance=None,
        issue_id=str(item.id),
        project_id=str(item.project_id),
        workspace_id=world.workspace.id,
        actor_id=world.other.id,
        issue_activities=rows,
        epoch=epoch or int(timezone.now().timestamp()),
    )
    return IssueActivity.objects.bulk_create(rows)


def key(item):
    return f"{item.project.identifier}-{item.sequence_id}"


@pytest.mark.django_db
class TestRemovedRelation:
    @pytest.fixture
    def removals(self, world):
        remove(world, world.secret_blocker, world.anchor)
        remove(world, world.neighbour, world.anchor)

    def activity_url(self, world, suffix=""):
        return f"/api/workspaces/{world.workspace.slug}/user-activity/{world.other.id}/{suffix}"

    def test_in_the_activity_of_the_person_who_removed_it(self, session_client, world, removals):
        response = session_client.get(self.activity_url(world))

        assert response.status_code == status.HTTP_200_OK
        rows = response.json()["results"]
        assert key(world.secret_blocker) not in [row["old_value"] for row in rows]
        assert key(world.neighbour) in [row["old_value"] for row in rows]

    def test_in_their_exported_activity(self, session_client, world, removals):
        response = session_client.post(
            self.activity_url(world, "export/"), {"date": timezone.now().date().isoformat()}, format="json"
        )

        assert response.status_code == status.HTTP_200_OK
        text = response.content.decode()
        assert key(world.secret_blocker) not in text
        assert key(world.neighbour) in text

    def test_in_the_history_of_a_guests_own_item(self, session_client, world):
        remove(world, world.secret_foreign, world.own)

        response = session_client.get(
            HISTORY_URL.format(slug=world.workspace.slug, project_id=world.guest.id, issue_id=world.own.id)
        )

        assert response.status_code == status.HTTP_200_OK
        world.assert_hides_secrets(response.json())

    def test_stays_in_the_history_when_the_reader_may_open_the_other_item(self, session_client, world):
        remove(world, world.neighbour, world.anchor)

        response = session_client.get(world.url(BASE + "/issues/{issue_id}/history/?activity_type=issue-property"))

        assert [row["old_value"] for row in response.json()] == [key(world.neighbour)]


@pytest.mark.django_db
class TestStoredRemovals:
    """Entries written before named the item they sit on instead of the other one."""

    def repair(self):
        migration = import_module("plane.db.migrations.0142_relation_removal_identifier")
        migration.name_the_other_item(apps, None)

    def as_written_before(self, rows):
        entry = rows[1]
        IssueActivity.objects.filter(pk=entry.pk).update(old_identifier=entry.issue_id)
        return entry

    def named(self, entry):
        entry.refresh_from_db()
        return entry.old_identifier

    def test_name_the_item_the_relation_was_removed_from(self, world):
        entry = self.as_written_before(remove(world, world.secret_blocker, world.anchor))

        self.repair()

        assert self.named(entry) == world.secret_blocker.id

    def test_are_told_apart_when_removed_in_the_same_second(self, world):
        epoch = int(timezone.now().timestamp())
        first = self.as_written_before(remove(world, world.secret_blocker, world.anchor, epoch))
        second = self.as_written_before(remove(world, world.neighbour, world.anchor, epoch))

        self.repair()

        assert self.named(first) == world.secret_blocker.id
        assert self.named(second) == world.neighbour.id

    def test_leaves_sound_entries_alone(self, world):
        rows = remove(world, world.secret_blocker, world.anchor)

        self.repair()

        assert [self.named(row) for row in rows] == [world.anchor.id, world.secret_blocker.id]
