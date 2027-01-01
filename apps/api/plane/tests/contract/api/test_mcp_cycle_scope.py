# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""A cycle's or module's list_workitems stays inside it whatever PQL the caller adds; the work item list ANDs every
pql parameter it is given."""

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import Cycle, CycleIssue, Issue, Project, ProjectMember
from plane.tests.contract.api.test_mcp import tool
from plane.utils import bots

pytestmark = pytest.mark.contract


@pytest.fixture
def setup(db, workspace, create_user):
    bot = bots.create_bot(workspace, "Claude", created_by=create_user)
    project = Project.objects.create(name="Cycles", identifier="CYS", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    bots.add_to_project(bot, project, 15)
    cycle = Cycle.objects.create(name="Sprint", project=project, workspace=workspace, owned_by=create_user)
    inside = Issue.objects.create(name="Inside", project=project, priority="high")
    Issue.objects.create(name="Outside", project=project, priority="urgent")
    CycleIssue.objects.create(issue=inside, cycle=cycle, project=project, workspace=workspace)
    token = bots.issue_token(bot, label="claude").token
    client, api_client = APIClient(), APIClient()
    client.credentials(HTTP_AUTHORIZATION="Bearer " + token)
    api_client.credentials(HTTP_X_API_KEY=token)
    return {"client": client, "api_client": api_client, "project": project, "cycle": cycle, "inside": inside}


@pytest.mark.django_db
def test_the_callers_pql_cannot_widen_the_cycle(setup):
    here = {"project_id": str(setup["project"].id), "cycle_id": str(setup["cycle"].id)}
    error, listed = tool(
        setup["client"], "cycle", action="list_workitems", pql='priority = "urgent" OR priority = "high"', **here
    )
    assert not error, listed
    assert [row["id"] for row in listed["results"]] == [str(setup["inside"].id)]

    error, message = tool(
        setup["client"], "cycle", action="list_workitems", pql='priority = "high") OR (priority = "urgent"', **here
    )
    assert error and "PQL error" in message


@pytest.mark.django_db
def test_the_list_ands_every_pql_parameter(setup, workspace):
    url = f"/api/v1/workspaces/{workspace.slug}/projects/{setup['project'].id}/work-items/"
    queries = [f'cycle = "{setup["cycle"].id}"', 'priority = "urgent" OR priority = "high"']
    response = setup["api_client"].get(url, {"pql": queries})
    assert response.status_code == status.HTTP_200_OK, response.data
    assert [str(row["id"]) for row in response.data["results"]] == [str(setup["inside"].id)]
