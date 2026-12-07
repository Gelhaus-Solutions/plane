# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Discovered-from in the web app's API: both sides of the one row, its history and who filed a follow-up."""

import json
from unittest import mock

import pytest
from django.utils import timezone
from rest_framework import status

from plane.bgtasks.issue_activities_task import create_issue_relation_activity, delete_issue_relation_activity
from plane.bgtasks.notification_task import notifications
from plane.db.models import (
    AgentSession,
    Issue,
    IssueActivity,
    IssueRelation,
    IssueSubscriber,
    Notification,
    Project,
    ProjectMember,
    State,
    User,
    UserNotificationPreference,
)
from plane.utils import bots
from plane.utils.issue_relation_mapper import FILED_COMMENT

pytestmark = pytest.mark.contract


@pytest.fixture
def bot(db, workspace, create_user):
    return bots.create_bot(workspace, "Claude", created_by=create_user)


@pytest.fixture
def project(db, workspace, create_user, bot):
    project = Project.objects.create(name="Follow", identifier="FOL", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    bots.add_to_project(bot, project, 15)
    return project


@pytest.fixture
def origin(project):
    return Issue.objects.create(name="Python parser", project=project)


@pytest.fixture
def follow_up(project):
    return Issue.objects.create(name="Corpus cases", project=project)


def relations_url(workspace, project, issue):
    return f"/api/workspaces/{workspace.slug}/projects/{project.id}/issues/{issue.id}/issue-relation/"


def link(follow_up, origin):
    return IssueRelation.objects.create(
        issue=follow_up,
        related_issue=origin,
        relation_type="discovered_from",
        project_id=follow_up.project_id,
        workspace_id=follow_up.workspace_id,
    )


def history(handler, issue, project, requested):
    activities = []
    handler(
        requested_data=json.dumps(requested),
        current_instance=None,
        issue_id=str(issue.id),
        project_id=str(project.id),
        workspace_id=project.workspace_id,
        actor_id=None,
        issue_activities=activities,
        epoch=0,
    )
    return activities


@pytest.mark.django_db
class TestList:
    def test_each_side_reads_its_own_name(self, session_client, workspace, project, origin, follow_up):
        row = link(follow_up, origin)

        seen = session_client.get(relations_url(workspace, project, follow_up)).json()
        assert [item["id"] for item in seen["discovered_from"]] == [str(origin.id)]
        assert seen["discovered_from"][0]["linked_at"][:19] == row.created_at.isoformat()[:19]
        assert seen["discovered"] == []

        back = session_client.get(relations_url(workspace, project, origin)).json()
        assert [item["id"] for item in back["discovered"]] == [str(follow_up.id)]
        assert back["discovered"][0]["filed_by_session"] is None
        assert back["discovered_from"] == []

    def test_a_follow_up_filed_by_a_session_names_it(self, session_client, workspace, project, bot, origin, follow_up):
        session = AgentSession.objects.create(
            workspace=workspace,
            bot=bot,
            external_id="s1",
            harness="claude-code",
            name="plane@6995b6f5",
            started_at=timezone.now(),
            last_seen_at=timezone.now(),
        )
        IssueActivity.objects.create(
            issue=follow_up, project=project, verb="created", comment="created the issue", agent_session=session
        )
        link(follow_up, origin)

        seen = session_client.get(relations_url(workspace, project, origin)).json()
        assert seen["discovered"][0]["filed_by_session"]["name"] == session.name


@pytest.mark.django_db
class TestCreate:
    def test_led_to_is_stored_from_the_follow_up(self, session_client, workspace, project, origin, follow_up):
        with mock.patch("plane.app.views.issue.relation.issue_activity"):
            response = session_client.post(
                relations_url(workspace, project, origin),
                {"relation_type": "discovered", "issues": [str(follow_up.id)]},
                format="json",
            )
        assert response.status_code == status.HTTP_201_CREATED, response.content
        assert [item["id"] for item in response.json()] == [str(follow_up.id)]
        assert IssueRelation.objects.get().issue_id == follow_up.id


@pytest.mark.django_db
class TestHistory:
    def test_a_removal_reads_the_other_way_on_the_other_item(self, project, origin, follow_up):
        for name, inverse in (("discovered_from", "discovered"), ("discovered", "discovered_from")):
            activities = history(
                delete_issue_relation_activity,
                follow_up,
                project,
                {"relation_type": name, "related_issue": str(origin.id)},
            )
            assert [activity.field for activity in activities] == [name, inverse]

    def test_a_link_made_with_the_item_is_marked_on_both_sides(self, project, origin, follow_up):
        requested = {"relation_type": "discovered_from", "issues": [str(origin.id)]}

        filed = history(create_issue_relation_activity, follow_up, project, {**requested, "filed": True})
        assert [activity.comment for activity in filed] == [FILED_COMMENT, FILED_COMMENT]

        added = history(create_issue_relation_activity, follow_up, project, requested)
        assert FILED_COMMENT not in [activity.comment for activity in added]

    def test_a_notification_carries_the_mark(self, project, origin, follow_up, create_user):
        reader = User.objects.create(email="reader@plane.so", username="reader")
        ProjectMember.objects.create(project=project, member=reader, role=15, is_active=True)
        UserNotificationPreference.objects.get_or_create(user=reader)
        IssueSubscriber.objects.create(issue=follow_up, subscriber=reader, project=project)
        # the task reads the work item's state
        follow_up.state = State.objects.create(name="Todo", color="#000000", group="unstarted", project=project)
        follow_up.save()
        activity = {
            "field": "discovered_from",
            "comment": FILED_COMMENT,
            "verb": "updated",
            "new_value": "FOL-1",
            "old_value": "",
            "issue_detail": {"id": str(follow_up.id)},
        }

        notifications(
            type="issue_relation.activity.created",
            issue_id=str(follow_up.id),
            project_id=str(project.id),
            actor_id=str(create_user.id),
            subscriber=False,
            issue_activities_created=json.dumps([activity]),
            requested_data=json.dumps({"relation_type": "discovered_from", "issues": [str(origin.id)]}),
            current_instance=None,
        )

        data = Notification.objects.get(receiver=reader).data["issue_activity"]
        assert data["activity_comment"] == FILED_COMMENT

    def test_the_public_create_asks_for_the_mark(self, api_key_client, workspace, project, origin):
        with mock.patch("plane.utils.discovered_from.issue_activity") as activity:
            response = api_key_client.post(
                f"/api/v1/workspaces/{workspace.slug}/projects/{project.id}/work-items/",
                {"name": "Backfill", "discovered_from": str(origin.id)},
                format="json",
            )
        assert response.status_code == status.HTTP_201_CREATED, response.content
        assert json.loads(activity.delay.call_args.kwargs["requested_data"])["filed"] is True
