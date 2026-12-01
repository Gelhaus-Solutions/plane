# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The duplicate guard (E31): a new work item comes back with the open items whose titles say the same."""

import pytest
from rest_framework import status

from plane.db.models import Issue, Project, ProjectMember, State
from plane.tests.contract.api.test_mcp import bot, bot_client, tool  # noqa: F401
from plane.utils import bots
from plane.utils.duplicates import words
from plane.utils.state_groups import default_states

pytestmark = pytest.mark.contract


@pytest.fixture
def project(db, workspace, create_user, bot):  # noqa: F811
    project = Project.objects.create(name="Dupes", identifier="DUP", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    bots.add_to_project(bot, project, 15)
    State.objects.bulk_create(default_states(project))
    return project


@pytest.fixture
def earlier(project):
    done = State.objects.filter(project=project, group="completed").first()
    return {
        "open": Issue.objects.create(name="Rotate the Vault token for GFabric", project=project),
        "closed": Issue.objects.create(name="Rotate Vault token GFabric", project=project, state=done),
        "other": Issue.objects.create(name="Upgrade the dashboard charts", project=project),
    }


def items_url(workspace, project):
    return f"/api/v1/workspaces/{workspace.slug}/projects/{project.id}/work-items/"


class TestLikelyDuplicates:
    def test_titles_become_their_words(self):
        assert words("Rotate the Vault token, for GFabric!") == {"rotate", "vault", "token", "gfabric"}

    @pytest.mark.django_db
    def test_a_create_names_open_items_with_the_same_title(self, api_key_client, workspace, project, earlier):
        response = api_key_client.post(
            items_url(workspace, project), {"name": "Rotate Vault token in GFabric"}, format="json"
        )
        assert response.status_code == status.HTTP_201_CREATED, response.content
        assert [row["id"] for row in response.data["likely_duplicates"]] == [str(earlier["open"].id)]

    @pytest.mark.django_db
    def test_nothing_alike_names_nothing(self, api_key_client, workspace, project, earlier):
        response = api_key_client.post(
            items_url(workspace, project), {"name": "Write the release notes"}, format="json"
        )
        assert response.data["likely_duplicates"] == []

    @pytest.mark.django_db
    def test_the_mcp_create_and_batch_say_so(self, bot_client, project, earlier):  # noqa: F811
        error, made = tool(bot_client, "workitem", action="create", project_id="DUP", name="Rotate GFabric Vault token")
        assert not error and made["likely_duplicates"][0]["name"] == "Rotate the Vault token for GFabric"
        error, batch = tool(
            bot_client,
            "workitem",
            action="batch_create",
            project_id="DUP",
            items=[{"name": "Upgrade dashboard charts"}, {"name": "Something new entirely"}],
        )
        assert not error, batch
        assert batch["results"][0]["likely_duplicates"][0]["name"] == "Upgrade the dashboard charts"
        assert "likely_duplicates" not in batch["results"][1]
