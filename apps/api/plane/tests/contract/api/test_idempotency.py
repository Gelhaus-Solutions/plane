# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.
# ruff: noqa: F811

"""Idempotency-Key on creates (E31): a retry gets the first answer instead of a second item or comment."""

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from plane.bgtasks.cleanup_task import delete_idempotency_keys
from plane.db.models import IdempotencyKey, Issue, IssueComment, Project, ProjectMember
from plane.tests.contract.api.test_mcp import bot, bot_client, tool  # noqa: F401
from plane.utils import bots

pytestmark = pytest.mark.contract


@pytest.fixture
def project(db, workspace, create_user, bot):
    project = Project.objects.create(name="Retries", identifier="RET", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    bots.add_to_project(bot, project, 15)
    return project


@pytest.fixture
def items_url(workspace, project):
    return f"/api/v1/workspaces/{workspace.slug}/projects/{project.id}/work-items/"


def send(client, url, body, key=None):
    extra = {"HTTP_IDEMPOTENCY_KEY": key} if key else {}
    return client.post(url, body, format="json", **extra)


class TestWorkItems:
    @pytest.mark.django_db
    def test_a_retry_returns_the_first_answer_and_makes_no_second_item(self, api_key_client, project, items_url):
        first = send(api_key_client, items_url, {"name": "File the report"}, "attempt-1")
        again = send(api_key_client, items_url, {"name": "File the report"}, "attempt-1")

        assert first.status_code == again.status_code == status.HTTP_201_CREATED
        assert again.json() == first.json()
        assert again["Idempotent-Replayed"] == "true"
        assert "Idempotent-Replayed" not in first
        assert Issue.objects.filter(project=project).count() == 1

    @pytest.mark.django_db
    def test_without_a_key_each_create_makes_an_item(self, api_key_client, project, items_url):
        send(api_key_client, items_url, {"name": "File the report"})
        send(api_key_client, items_url, {"name": "File the report"})
        assert Issue.objects.filter(project=project).count() == 2

    @pytest.mark.django_db
    def test_a_key_used_for_another_request_is_refused(self, api_key_client, project, items_url):
        send(api_key_client, items_url, {"name": "File the report"}, "attempt-1")
        other = send(api_key_client, items_url, {"name": "Something else"}, "attempt-1")

        assert other.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        assert other.json()["code"] == "idempotency_key_reused"
        assert list(Issue.objects.filter(project=project).values_list("name", flat=True)) == ["File the report"]

    @pytest.mark.django_db
    def test_a_failed_request_can_be_corrected_under_the_same_key(self, api_key_client, project, items_url):
        refused = send(api_key_client, items_url, {"description_html": "<p>no name</p>"}, "attempt-1")
        assert refused.status_code == status.HTTP_400_BAD_REQUEST
        assert not IdempotencyKey.objects.exists()

        fixed = send(api_key_client, items_url, {"name": "Now with a name"}, "attempt-1")
        assert fixed.status_code == status.HTTP_201_CREATED

    @pytest.mark.django_db
    def test_a_request_still_running_is_told_to_wait(self, api_key_client, project, items_url):
        body = {"name": "Slow one"}
        send(api_key_client, items_url, body, "attempt-1")
        IdempotencyKey.objects.update(status_code=None, response=None)

        waiting = send(api_key_client, items_url, body, "attempt-1")
        assert waiting.status_code == status.HTTP_409_CONFLICT
        assert waiting.json()["code"] == "idempotency_key_in_flight"
        assert Issue.objects.filter(project=project).count() == 1

    @pytest.mark.django_db
    def test_a_key_is_one_callers_own(self, api_key_client, workspace, project, items_url, bot):
        agent = APIClient()
        agent.credentials(HTTP_X_API_KEY=bots.issue_token(bot).token)

        send(api_key_client, items_url, {"name": "Mine"}, "shared-name")
        theirs = send(agent, items_url, {"name": "Theirs"}, "shared-name")

        assert theirs.status_code == status.HTTP_201_CREATED
        assert Issue.objects.filter(project=project).count() == 2

    @pytest.mark.django_db
    def test_a_key_past_its_day_is_forgotten(self, api_key_client, project, items_url):
        send(api_key_client, items_url, {"name": "Yesterday"}, "attempt-1")
        IdempotencyKey.objects.update(created_at=timezone.now() - timedelta(hours=25))

        again = send(api_key_client, items_url, {"name": "Today"}, "attempt-1")
        assert again.status_code == status.HTTP_201_CREATED
        assert Issue.objects.filter(project=project).count() == 2

    @pytest.mark.django_db
    def test_the_daily_cleanup_deletes_the_old_keys_only(self, api_key_client, project, items_url):
        send(api_key_client, items_url, {"name": "Old"}, "old")
        send(api_key_client, items_url, {"name": "New"}, "new")
        IdempotencyKey.objects.filter(key="old").update(created_at=timezone.now() - timedelta(hours=25))

        assert delete_idempotency_keys() == 1
        assert list(IdempotencyKey.objects.values_list("key", flat=True)) == ["new"]

    @pytest.mark.django_db
    def test_a_key_that_is_too_long_is_refused(self, api_key_client, project, items_url):
        response = send(api_key_client, items_url, {"name": "Long key"}, "k" * 256)
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert response.json()["code"] == "idempotency_key_invalid"
        assert not Issue.objects.filter(project=project).exists()


class TestComments:
    @pytest.mark.django_db
    def test_a_retried_comment_is_made_once(self, api_key_client, workspace, project):
        issue = Issue.objects.create(name="Discuss", project=project)
        url = f"/api/v1/workspaces/{workspace.slug}/projects/{project.id}/work-items/{issue.id}/comments/"

        first = send(api_key_client, url, {"comment_html": "<p>Looks good</p>"}, "comment-1")
        again = send(api_key_client, url, {"comment_html": "<p>Looks good</p>"}, "comment-1")

        assert first.status_code == again.status_code == status.HTTP_201_CREATED
        assert again.json() == first.json()
        assert IssueComment.objects.filter(issue=issue).count() == 1


class TestMcp:
    @pytest.mark.django_db
    def test_a_retried_create_returns_the_item_marked_existing(self, bot_client, project):
        args = {"action": "create", "project_id": str(project.id), "name": "Once", "idempotency_key": "tool-1"}
        error, first = tool(bot_client, "workitem", **args)
        again_error, again = tool(bot_client, "workitem", **args)

        assert not error and not again_error
        assert again["id"] == first["id"] and again["existing"] is True
        assert "existing" not in first
        assert Issue.objects.filter(project=project).count() == 1

    @pytest.mark.django_db
    def test_a_retried_comment_returns_the_comment_marked_existing(self, bot_client, project):
        issue = Issue.objects.create(name="Discuss", project=project)
        args = {
            "action": "create",
            "project_id": str(project.id),
            "workitem_id": str(issue.id),
            "comment_html": "<p>Seen</p>",
            "idempotency_key": "tool-2",
        }
        tool(bot_client, "workitem_comment", **args)
        error, again = tool(bot_client, "workitem_comment", **args)

        assert not error and again["existing"] is True
        assert IssueComment.objects.filter(issue=issue).count() == 1
