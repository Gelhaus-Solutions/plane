# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Bulk changes by PQL (E32): a dry run changes nothing and says how many and which; a run changes every match."""

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import Issue, IssueLabel, Label, Project, ProjectMember, State
from plane.tests.contract.api.test_mcp import tool
from plane.utils.state_groups import default_states

pytestmark = pytest.mark.contract

OPEN = "stateGroup IN openStates()"


@pytest.fixture
def project(db, workspace, create_user):
    project = Project.objects.create(name="Bulk", identifier="BLK", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    State.objects.bulk_create(default_states(project))
    return project


@pytest.fixture
def items(project):
    done = State.objects.filter(project=project, group="completed").first()
    open_items = [Issue.objects.create(name=f"Open {n}", project=project) for n in range(3)]
    closed = Issue.objects.create(name="Closed", project=project, state=done)
    return open_items, closed


def bulk_url(workspace, project):
    return f"/api/v1/workspaces/{workspace.slug}/projects/{project.id}/work-items/bulk/"


def post(client, workspace, project, **body):
    return client.post(bulk_url(workspace, project), body, format="json")


class TestBulk:
    @pytest.mark.django_db
    def test_a_dry_run_changes_nothing(self, api_key_client, workspace, project, items):
        open_items, _ = items
        response = post(api_key_client, workspace, project, pql=OPEN, set={"priority": "high"})
        assert response.status_code == status.HTTP_200_OK, response.content
        assert response.data["dry_run"] is True and response.data["count"] == 3
        assert [row["name"] for row in response.data["sample"]] == ["Open 0", "Open 1", "Open 2"]
        assert set(Issue.objects.filter(project=project).values_list("priority", flat=True)) == {"none"}

    @pytest.mark.django_db
    def test_a_run_changes_every_match_and_nothing_else(self, api_key_client, workspace, project, items):
        open_items, closed = items
        response = post(api_key_client, workspace, project, pql=OPEN, set={"priority": "high"}, dry_run=False)
        assert response.status_code == status.HTTP_200_OK, response.content
        assert (response.data["done"], response.data["failed"]) == (3, 0)
        assert {Issue.objects.get(pk=i.pk).priority for i in open_items} == {"high"}
        assert Issue.objects.get(pk=closed.pk).priority == "none"

    @pytest.mark.django_db
    def test_labels_are_added_to_what_each_item_has(self, api_key_client, workspace, project, items):
        open_items, _ = items
        bug = Label.objects.create(project=project, name="bug", color="#f00")
        ops = Label.objects.create(project=project, name="ops", color="#0f0")
        IssueLabel.objects.create(issue=open_items[0], label=ops, project=project)
        response = post(api_key_client, workspace, project, pql=OPEN, set={"add_labels": [str(bug.id)]}, dry_run=False)
        assert response.data["done"] == 3, response.data
        labels = {
            issue.name: set(
                IssueLabel.objects.filter(issue=issue, deleted_at__isnull=True).values_list("label__name", flat=True)
            )
            for issue in open_items
        }
        assert labels == {"Open 0": {"bug", "ops"}, "Open 1": {"bug"}, "Open 2": {"bug"}}

    @pytest.mark.django_db
    def test_the_limit_and_what_set_takes(self, api_key_client, workspace, project, items):
        over = post(api_key_client, workspace, project, pql=OPEN, set={"priority": "low"}, dry_run=False, limit=2)
        assert over.status_code == status.HTTP_400_BAD_REQUEST and over.data["count"] == 3
        assert "error" in post(api_key_client, workspace, project, pql=OPEN, set={"priority": "low"}, limit=2).data
        refused = post(api_key_client, workspace, project, pql=OPEN, set={"name": "Same"})
        assert refused.status_code == status.HTTP_400_BAD_REQUEST and "cannot change name" in refused.data["error"]
        wrong = post(api_key_client, workspace, project, pql=OPEN, set={"state": "not-a-state"})
        assert wrong.status_code == status.HTTP_200_OK and "state" in wrong.data["errors"]

    @pytest.mark.django_db
    def test_the_mcp_tool_names_the_state(self, api_token, project, items):
        open_items, _ = items
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Bearer " + api_token.token)
        error, dry = tool(client, "workitem_bulk", project_id="BLK", pql=OPEN, set={"state": "Done"})
        assert not error and dry["dry_run"] is True and dry["count"] == 3
        error, ran = tool(client, "workitem_bulk", project_id="BLK", pql=OPEN, set={"state": "Done"}, dry_run=False)
        assert not error and ran["done"] == 3, ran
        assert {Issue.objects.get(pk=i.pk).state.group for i in open_items} == {"completed"}
