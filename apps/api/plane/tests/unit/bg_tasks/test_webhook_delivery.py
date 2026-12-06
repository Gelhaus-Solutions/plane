# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""
Webhook deliveries (E32): one delivery per write with every changed field, a per-object sequence number, and a
timestamped signature next to the legacy one.
"""

import hashlib
import hmac
import json
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
import requests

from plane.bgtasks.webhook_task import model_activity, webhook_activity, webhook_send_task
from plane.db.models import Issue, Project, ProjectMember, State, Webhook, WebhookSequence
from plane.utils.state_groups import default_states

pytestmark = pytest.mark.unit

SECRET = "plane_wh_test-secret"


@pytest.fixture
def project(db, workspace, create_user):
    project = Project.objects.create(name="Hooks", identifier="HK", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    State.objects.bulk_create(default_states(project))
    return project


@pytest.fixture
def issue(project):
    return Issue.objects.create(name="First", project=project)


@pytest.fixture
def webhook(workspace):
    return Webhook.objects.create(workspace=workspace, url="https://hooks.example.com/a", issue=True, secret_key=SECRET)


def run_model_activity(issue, workspace, create_user, current, requested):
    with patch("plane.bgtasks.webhook_task.webhook_activity.delay") as delay:
        model_activity(
            model_name="issue",
            model_id=str(issue.id),
            requested_data=requested,
            current_instance=json.dumps(current),
            actor_id=str(create_user.id),
            slug=workspace.slug,
        )
    return delay


def run_webhook_activity(issue, workspace, create_user, **kwargs):
    defaults = dict(
        event="issue",
        verb="updated",
        field=None,
        old_value=None,
        new_value=None,
        actor_id=str(create_user.id),
        slug=workspace.slug,
        current_site="https://plane.example.com",
        event_id=str(issue.id),
        old_identifier=None,
        new_identifier=None,
    )
    defaults.update(kwargs)
    with patch("plane.bgtasks.webhook_task.webhook_send_task.delay") as delay:
        webhook_activity(**defaults)
    return delay


class TestOneDeliveryPerWrite:
    def test_every_changed_field_goes_out_in_one_delivery(self, issue, workspace, create_user):
        delay = run_model_activity(
            issue,
            workspace,
            create_user,
            current={"name": "First", "priority": "none", "description": "same"},
            requested={"name": "Second", "priority": "high", "description": "same"},
        )

        assert delay.call_count == 1
        kwargs = delay.call_args.kwargs
        assert kwargs["verb"] == "updated"
        assert kwargs["changes"] == {
            "name": {"old": "First", "new": "Second"},
            "priority": {"old": "none", "new": "high"},
        }
        # More than one field changed: the single-field slots stay empty
        assert kwargs["field"] is None and kwargs["old_value"] is None and kwargs["new_value"] is None

    def test_a_single_changed_field_keeps_the_old_slots_filled(self, issue, workspace, create_user):
        delay = run_model_activity(
            issue, workspace, create_user, current={"name": "First"}, requested={"name": "Second"}
        )

        kwargs = delay.call_args.kwargs
        assert (kwargs["field"], kwargs["old_value"], kwargs["new_value"]) == ("name", "First", "Second")
        assert kwargs["changes"] == {"name": {"old": "First", "new": "Second"}}

    def test_a_write_that_changes_nothing_sends_nothing(self, issue, workspace, create_user):
        delay = run_model_activity(
            issue,
            workspace,
            create_user,
            current={"name": "First", "unrelated": 1},
            requested={"name": "First", "not_in_current": "x"},
        )

        assert delay.call_count == 0

    def test_a_create_is_one_delivery_without_changes(self, issue, workspace, create_user):
        with patch("plane.bgtasks.webhook_task.webhook_activity.delay") as delay:
            model_activity(
                model_name="issue",
                model_id=str(issue.id),
                requested_data={"name": "First"},
                current_instance=None,
                actor_id=str(create_user.id),
                slug=workspace.slug,
            )

        assert delay.call_count == 1
        assert delay.call_args.kwargs["verb"] == "created"
        assert delay.call_args.kwargs.get("changes") is None

    def test_the_payload_carries_changes_and_the_old_slots(self, issue, workspace, create_user, webhook):
        delay = run_webhook_activity(
            issue,
            workspace,
            create_user,
            field="name",
            old_value="First",
            new_value="Second",
            changes={"name": {"old": "First", "new": "Second"}},
        )

        activity = delay.call_args.kwargs["activity"]
        assert activity["field"] == "name" and activity["old_value"] == "First" and activity["new_value"] == "Second"
        assert activity["changes"] == {"name": {"old": "First", "new": "Second"}}

    def test_a_create_has_empty_changes(self, issue, workspace, create_user, webhook):
        delay = run_webhook_activity(issue, workspace, create_user, verb="created")

        assert delay.call_args.kwargs["activity"]["changes"] == {}


class TestSequence:
    def test_numbers_count_up_per_object(self, issue, workspace, create_user, webhook, project):
        other = Issue.objects.create(name="Other", project=project)

        first = run_webhook_activity(issue, workspace, create_user).call_args.kwargs["sequence"]
        second = run_webhook_activity(issue, workspace, create_user).call_args.kwargs["sequence"]
        elsewhere = run_webhook_activity(other, workspace, create_user).call_args.kwargs["sequence"]

        assert (first, second) == (1, 2)
        assert elsewhere == 1

    def test_every_webhook_of_one_write_gets_the_same_number(self, issue, workspace, create_user, webhook):
        Webhook.objects.create(workspace=workspace, url="https://hooks.example.com/b", issue=True)

        delay = run_webhook_activity(issue, workspace, create_user)

        assert delay.call_count == 2
        assert {call.kwargs["sequence"] for call in delay.call_args_list} == {1}

    def test_a_write_nobody_listens_to_takes_no_number(self, issue, workspace, create_user):
        delay = run_webhook_activity(issue, workspace, create_user)

        assert delay.call_count == 0
        assert not WebhookSequence.objects.exists()

    def test_a_webhook_that_does_not_subscribe_takes_no_number(self, issue, workspace, create_user):
        Webhook.objects.create(workspace=workspace, url="https://hooks.example.com/c", cycle=True)

        run_webhook_activity(issue, workspace, create_user)

        assert not WebhookSequence.objects.exists()

    def test_a_deleted_object_still_gets_a_number(self, issue, workspace, create_user, webhook):
        run_webhook_activity(issue, workspace, create_user)

        delay = run_webhook_activity(issue, workspace, create_user, verb="deleted")

        assert delay.call_args.kwargs["sequence"] == 2
        assert delay.call_args.kwargs["event_data"] == {"id": str(issue.id)}

    def test_a_vanished_object_sends_nothing_and_takes_no_number(self, workspace, create_user, webhook):
        delay = run_webhook_activity(MagicMock(id=uuid4()), workspace, create_user, event_id=str(uuid4()))

        assert delay.call_count == 0
        assert not WebhookSequence.objects.exists()

    def test_the_counter_belongs_to_the_object_not_the_event_kind(self, workspace):
        object_id = uuid4()

        assert WebhookSequence.next_value(workspace.id, "issue", object_id) == 1
        assert WebhookSequence.next_value(workspace.id, "issue", object_id) == 2
        assert WebhookSequence.next_value(workspace.id, "cycle", object_id) == 1


def send(webhook, workspace, sequence=7, **kwargs):
    response = MagicMock(spec=requests.Response)
    response.status_code = 200
    response.headers = {}
    response.text = "ok"
    arguments = dict(
        webhook_id=str(webhook.id),
        slug=workspace.slug,
        event="issue",
        event_data={"id": "abc", "name": "Çafé"},
        action="updated",
        current_site="https://plane.example.com",
        activity={"field": None, "changes": {}},
        sequence=sequence,
    )
    arguments.update(kwargs)
    with patch("plane.bgtasks.webhook_task.pinned_fetch", return_value=response) as fetch:
        webhook_send_task.apply(kwargs=arguments).get()
    return fetch


def expected(secret, message):
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


class TestSignature:
    def test_the_body_carries_the_sequence_number(self, workspace, webhook):
        fetch = send(webhook, workspace, sequence=7)

        assert json.loads(fetch.call_args.kwargs["data"])["sequence"] == 7

    def test_the_legacy_signature_is_an_hmac_of_the_body_alone(self, workspace, webhook):
        fetch = send(webhook, workspace)

        body = fetch.call_args.kwargs["data"]
        assert fetch.call_args.kwargs["headers"]["X-Plane-Signature"] == expected(SECRET, body)

    def test_the_timestamped_signature_covers_timestamp_and_body(self, workspace, webhook):
        fetch = send(webhook, workspace)

        headers = fetch.call_args.kwargs["headers"]
        body = fetch.call_args.kwargs["data"]
        timestamp = headers["X-Plane-Timestamp"]
        assert timestamp.isdigit()
        assert (
            headers["X-Plane-Signature-256"] == f"t={timestamp},v1={expected(SECRET, timestamp.encode() + b'.' + body)}"
        )

    def test_the_signed_bytes_are_the_sent_bytes(self, workspace, webhook):
        fetch = send(webhook, workspace)

        assert isinstance(fetch.call_args.kwargs["data"], bytes)
        assert "json" not in fetch.call_args.kwargs
        # Non-ASCII text is escaped, so the receiver's bytes cannot differ from ours
        assert fetch.call_args.kwargs["data"].isascii()

    def test_a_new_timestamp_for_every_attempt(self, workspace, webhook):
        with patch("plane.bgtasks.webhook_task.time.time", side_effect=[1000.0, 1060.0]):
            first = send(webhook, workspace).call_args.kwargs["headers"]
            second = send(webhook, workspace).call_args.kwargs["headers"]

        assert first["X-Plane-Timestamp"] == "1000" and second["X-Plane-Timestamp"] == "1060"
        assert first["X-Plane-Signature-256"] != second["X-Plane-Signature-256"]

    def test_a_replay_with_another_timestamp_does_not_verify(self, workspace, webhook):
        fetch = send(webhook, workspace)

        headers = fetch.call_args.kwargs["headers"]
        body = fetch.call_args.kwargs["data"]
        forged = expected(SECRET, b"1." + body)
        assert headers["X-Plane-Signature-256"].split("v1=")[1] != forged

    def test_without_a_secret_nothing_is_signed(self, workspace, webhook):
        Webhook.objects.filter(pk=webhook.pk).update(secret_key="")

        headers = send(webhook, workspace).call_args.kwargs["headers"]

        assert "X-Plane-Signature" not in headers
        assert "X-Plane-Signature-256" not in headers
        assert "X-Plane-Timestamp" not in headers

    def test_a_delivery_queued_before_the_upgrade_still_sends(self, workspace, webhook):
        fetch = send(webhook, workspace, sequence=None)

        assert json.loads(fetch.call_args.kwargs["data"])["sequence"] is None
