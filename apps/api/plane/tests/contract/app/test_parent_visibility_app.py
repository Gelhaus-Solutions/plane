# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""A guest without "view all" opens only their own items. Their item's parent and sub-items may be someone else's:
history, notices, mail and the work brief name neither."""

import json

import pytest
from django.core.serializers.json import DjangoJSONEncoder
from django.utils import timezone
from rest_framework import status

from plane.app.serializers import IssueActivitySerializer
from plane.bgtasks.issue_activities_task import track_parent
from plane.bgtasks.notification_task import notifications
from plane.db.models import EmailNotificationLog, Issue, IssueActivity, IssueSubscriber, Notification
from plane.tests.contract.app.test_relation_visibility_app import World

pytestmark = pytest.mark.contract

HISTORY_URL = "/api/workspaces/{slug}/projects/{project_id}/issues/{issue_id}/history/?activity_type=issue-property"


@pytest.fixture
def world(db, workspace, create_user):
    return World(workspace, create_user)


@pytest.fixture
def own_parent(world):
    return world.issue(world.guest, "Visible own parent", world.reader)


def key(item):
    return f"{item.project.identifier}-{item.sequence_id}"


def reparent(world, old, new):
    """The entry moving the guest's item from ``old`` to ``new`` leaves, written as the activity task writes it."""
    rows = []
    track_parent(
        requested_data={"parent_id": str(new.id) if new else None},
        current_instance={"parent_id": str(old.id) if old else None},
        issue_id=str(world.own.id),
        project_id=str(world.guest.id),
        workspace_id=world.workspace.id,
        actor_id=world.other.id,
        issue_activities=rows,
        epoch=int(timezone.now().timestamp()),
    )
    return IssueActivity.objects.bulk_create(rows)


def notify(world, rows, requested_data=None, current_instance=None):
    notifications(
        type="issue.activity.updated",
        issue_id=str(world.own.id),
        project_id=str(world.guest.id),
        actor_id=str(world.other.id),
        subscriber=False,
        issue_activities_created=json.dumps(IssueActivitySerializer(rows, many=True).data, cls=DjangoJSONEncoder),
        requested_data=requested_data,
        current_instance=current_instance,
    )


def sent_to(user):
    return [row.data["issue_activity"]["new_value"] for row in Notification.objects.filter(receiver=user)]


@pytest.mark.django_db
class TestParentHistory:
    def test_leaves_out_a_new_parent_the_reader_may_not_open(self, session_client, world, own_parent):
        reparent(world, None, world.secret_foreign)
        reparent(world, None, own_parent)

        response = session_client.get(
            HISTORY_URL.format(slug=world.workspace.slug, project_id=world.guest.id, issue_id=world.own.id)
        )

        assert response.status_code == status.HTTP_200_OK
        world.assert_hides_secrets(response.json())
        assert [row["new_value"] for row in response.json()] == [key(own_parent)]


@pytest.mark.django_db
class TestParentNotices:
    def test_none_names_a_new_parent_the_receiver_may_not_open(self, world, own_parent):
        IssueSubscriber.objects.create(issue=world.own, project=world.guest, subscriber=world.reader)

        notify(world, reparent(world, None, world.secret_foreign) + reparent(world, None, own_parent))

        assert sent_to(world.reader) == [key(own_parent)]

    def test_nor_does_a_mention_or_its_mail(self, world, own_parent):
        mention = (
            f'<mention-component entity_identifier="{world.reader.id}" entity_name="user_mention"></mention-component>'
        )

        notify(
            world,
            reparent(world, None, world.secret_foreign) + reparent(world, None, own_parent),
            requested_data=json.dumps({"description_html": f"<p>{mention}</p>"}),
            current_instance=json.dumps({"description_html": "<p></p>"}),
        )

        assert sent_to(world.reader) == [key(own_parent)]
        mails = EmailNotificationLog.objects.all()
        assert [(mail.receiver_id, mail.data["issue_activity"]["new_value"]) for mail in mails] == [
            (world.reader.id, key(own_parent))
        ]


@pytest.mark.django_db
class TestWorkBrief:
    def brief(self, client, world):
        url = f"/api/v1/workspaces/{world.workspace.slug}/projects/{world.guest.id}/work-items/{world.own.id}/brief/"
        response = client.get(url + "?detail=detailed")
        assert response.status_code == status.HTTP_200_OK
        return response.json()

    def child(self, world, name, author):
        child = world.issue(world.guest, name, author)
        Issue.objects.filter(pk=child.pk).update(parent=world.own)
        return child

    def test_leaves_out_a_parent_the_reader_may_not_open(self, api_key_client, world):
        Issue.objects.filter(pk=world.own.pk).update(parent=world.secret_foreign)

        assert self.brief(api_key_client, world)["parent"] is None

    def test_names_a_parent_the_reader_may_open(self, api_key_client, world, own_parent):
        Issue.objects.filter(pk=world.own.pk).update(parent=own_parent)

        assert self.brief(api_key_client, world)["parent"]["name"] == "Visible own parent"

    def test_lists_and_counts_only_the_sub_items_the_reader_may_open(self, api_key_client, world):
        self.child(world, "Visible own child", world.reader)
        secret = self.child(world, "Secret child", world.other)

        sub_items = self.brief(api_key_client, world)["sub_items"]

        assert [row["name"] for row in sub_items["items"]] == ["Visible own child"]
        assert (sub_items["total"], sub_items["open"]) == (1, 1)
        assert str(secret.id) not in json.dumps(sub_items)
