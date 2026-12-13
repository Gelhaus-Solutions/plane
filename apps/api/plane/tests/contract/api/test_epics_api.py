# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Epics on the public API and the MCP epic tool (E11): the same rules as the app, behind a key, with the estimate
roll-up."""

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import Estimate, EstimatePoint, Issue, Project, ProjectMember, State
from plane.tests.contract.api.test_mcp import tool
from plane.utils.state_groups import default_states

pytestmark = pytest.mark.contract


@pytest.fixture
def project(db, workspace, create_user):
    project = Project.objects.create(name="Epics", identifier="EPA", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    State.objects.bulk_create(default_states(project))
    return project


def base(workspace, project):
    return f"/api/v1/workspaces/{workspace.slug}/projects/{project.id}"


class TestEpicsAPI:
    @pytest.mark.django_db
    def test_create_list_update_and_waves(self, api_key_client, workspace, project):
        wave = api_key_client.post(
            f"{base(workspace, project)}/epic-waves/", {"code": "W1", "name": "First"}, format="json"
        )
        assert wave.status_code == status.HTTP_201_CREATED, wave.content
        epic = api_key_client.post(
            f"{base(workspace, project)}/epics/", {"name": "E07 PQL", "wave_id": wave.data["id"]}, format="json"
        )
        assert epic.status_code == status.HTTP_201_CREATED, epic.content
        listed = api_key_client.get(f"{base(workspace, project)}/epics/").data
        assert [(row["name"], row["wave_id"]) for row in listed] == [("E07 PQL", wave.data["id"])]
        update = api_key_client.post(
            f"{base(workspace, project)}/epics/{epic.data['id']}/updates/", {"health": "at_risk"}, format="json"
        )
        assert update.status_code == status.HTTP_201_CREATED
        assert APIClient().get(f"{base(workspace, project)}/epics/").status_code == status.HTTP_401_UNAUTHORIZED

    @pytest.mark.django_db
    def test_the_estimate_rolls_up_from_numeric_children(self, api_key_client, workspace, project):
        epic = api_key_client.post(f"{base(workspace, project)}/epics/", {"name": "E09 UI"}, format="json").data
        estimate = Estimate.objects.create(name="Points", type="points", project=project)
        points = {
            v: EstimatePoint.objects.create(estimate=estimate, key=k, value=v, project=project)
            for k, v in enumerate(("2", "3"))
        }
        done = State.objects.filter(project=project, group="completed").first()
        Issue.objects.create(name="a", project=project, parent_id=epic["id"], estimate_point=points["2"], state=done)
        Issue.objects.create(name="b", project=project, parent_id=epic["id"], estimate_point=points["3"])
        row = api_key_client.get(f"{base(workspace, project)}/epics/").data[0]
        assert row["estimate"] == {"total": 5, "done": 2}

    @pytest.mark.django_db
    def test_the_mcp_tool_names_an_epic_by_key(self, api_token, workspace, project):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Bearer " + api_token.token)
        error, made = tool(client, "epic", action="create", project_id="EPA", name="E10 Properties", size="M")
        assert not error, made
        key = f"EPA-{made['sequence_id']}"
        error, page = tool(client, "epic", action="retrieve", workitem_id=key)
        assert not error and page["size"] == "M" and "burnup" in page
        error, posted = tool(client, "epic", action="post_update", workitem_id=key, health="on_track", body="Fine")
        assert not error and posted["health"] == "on_track"
        error, listed = tool(client, "epic", action="list")
        assert not error and [row["name"] for row in listed["results"]] == ["E10 Properties"]
