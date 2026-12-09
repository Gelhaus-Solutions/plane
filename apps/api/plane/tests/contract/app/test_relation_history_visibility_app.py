# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""History entries and notifications about a relation carry the other item's key: a reader who may not open that
item gets neither."""

import json

import pytest
from django.core.serializers.json import DjangoJSONEncoder
from django.utils import timezone
from rest_framework import status

from plane.app.serializers import IssueActivitySerializer
from plane.bgtasks.notification_task import notifications
from plane.db.models import IssueSubscriber, Notification
from plane.tests.contract.app.test_relation_visibility_app import BASE, World

pytestmark = pytest.mark.contract


@pytest.fixture
def world(db, workspace, create_user):
    return World(workspace, create_user)


@pytest.mark.django_db
class TestHistory:
    @pytest.fixture
    def entries(self, world):
        world.history("blocked_by", world.secret_blocker)
        world.history("relates_to", world.secret_foreign)
        world.history("relates_to", world.neighbour)

    def relation_entries(self, rows):
        return [row for row in rows if row.get("field") in ("blocked_by", "relates_to")]

    def test_of_a_work_item(self, session_client, world, entries):
        response = session_client.get(world.url(BASE + "/issues/{issue_id}/history/?activity_type=issue-property"))

        assert response.status_code == status.HTTP_200_OK
        rows = self.relation_entries(response.json())
        world.assert_hides_secrets(rows)
        assert [row["new_value"] for row in rows] == [f"OPEN-{world.neighbour.sequence_id}"]

    def test_of_a_person(self, session_client, world, entries):
        url = f"/api/workspaces/{world.workspace.slug}/user-activity/{world.reader.id}/"

        response = session_client.get(url)

        assert response.status_code == status.HTTP_200_OK
        rows = self.relation_entries(response.json()["results"])
        world.assert_hides_secrets(rows)
        assert f"OPEN-{world.neighbour.sequence_id}" in [row["new_value"] for row in rows]

    def test_of_a_person_exported(self, session_client, world, entries):
        url = f"/api/workspaces/{world.workspace.slug}/user-activity/{world.reader.id}/export/"

        response = session_client.post(url, {"date": timezone.now().date().isoformat()}, format="json")

        assert response.status_code == status.HTTP_200_OK
        text = response.content.decode()
        world.assert_hides_secrets(text)
        assert f"OPEN-{world.neighbour.sequence_id}" in text

    def test_of_oneself(self, session_client, world, entries):
        response = session_client.get("/api/users/me/activities/")

        assert response.status_code == status.HTTP_200_OK
        rows = [row for row in response.json()["results"] if row["issue"] == str(world.anchor.id)]
        world.assert_hides_secrets(rows)
        assert f"OPEN-{world.neighbour.sequence_id}" in [row["new_value"] for row in rows]


@pytest.mark.django_db
class TestNotifications:
    def test_no_notice_of_a_relation_to_an_item_the_receiver_may_not_open(self, world):
        IssueSubscriber.objects.create(issue=world.anchor, project=world.open, subscriber=world.reader)
        rows = world.history("blocked_by", world.secret_blocker) + world.history("relates_to", world.neighbour)

        notifications(
            type="issue_relation.activity.created",
            issue_id=str(world.anchor.id),
            project_id=str(world.open.id),
            actor_id=str(world.other.id),
            subscriber=False,
            issue_activities_created=json.dumps(IssueActivitySerializer(rows, many=True).data, cls=DjangoJSONEncoder),
            requested_data=None,
            current_instance=None,
        )

        sent = [row.data["issue_activity"] for row in Notification.objects.filter(receiver=world.reader)]
        assert [entry["new_value"] for entry in sent] == [f"OPEN-{world.neighbour.sequence_id}"]
