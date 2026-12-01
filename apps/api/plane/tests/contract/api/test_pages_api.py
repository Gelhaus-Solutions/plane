# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Project pages on the public API and the MCP page tool: the app's rules behind a key; content only on create."""

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import Page, Project, ProjectMember, ProjectPage, User
from plane.tests.contract.api.test_mcp import tool
from plane.utils import bots

pytestmark = pytest.mark.contract


@pytest.fixture
def project(db, workspace, create_user):
    project = Project.objects.create(name="Docs", identifier="DOC", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    return project


def pages(workspace, project, *parts):
    return "/".join([f"/api/v1/workspaces/{workspace.slug}/projects/{project.id}/pages", *map(str, parts)]) + "/"


@pytest.mark.django_db
def test_a_page_is_made_with_its_content_and_renamed_without_it(api_key_client, workspace, project):
    made = api_key_client.post(
        pages(workspace, project), {"name": "Runbook", "description_html": "<p>Step one</p>"}, format="json"
    )
    assert made.status_code == status.HTTP_201_CREATED, made.data
    page = Page.objects.get(pk=made.data["id"])
    assert (page.description_html, page.description_binary) == ("<p>Step one</p>", None)

    url = pages(workspace, project, page.id)
    refused = api_key_client.patch(url, {"description_html": "<p>Gone</p>"}, format="json")
    assert refused.status_code == status.HTTP_400_BAD_REQUEST
    renamed = api_key_client.patch(url, {"name": "Runbook v2"}, format="json")
    assert renamed.status_code == status.HTTP_200_OK, renamed.data
    page.refresh_from_db()
    assert (page.name, page.description_html) == ("Runbook v2", "<p>Step one</p>")
    assert api_key_client.get(url).data["description_html"] == "<p>Step one</p>"


@pytest.mark.django_db
def test_a_document_body_is_refused_on_create(api_key_client, workspace, project):
    response = api_key_client.post(
        pages(workspace, project), {"name": "Raw", "description_binary": "AAAA"}, format="json"
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert not Page.objects.filter(name="Raw").exists()


@pytest.mark.django_db
def test_someone_elses_private_page_stays_private(api_key_client, workspace, project):
    other = User.objects.create(email="writer@plane.so", username="writer")
    ProjectMember.objects.create(project=project, member=other, role=15, is_active=True)
    private = Page.objects.create(workspace=workspace, owned_by=other, access=Page.PRIVATE_ACCESS, name="Diary")
    ProjectPage.objects.create(workspace=workspace, project=project, page=private)

    listed = api_key_client.get(pages(workspace, project)).data
    assert "Diary" not in [row["name"] for row in listed]
    assert api_key_client.get(pages(workspace, project, private.id)).status_code in (403, 404)
    assert APIClient().get(pages(workspace, project)).status_code == status.HTTP_401_UNAUTHORIZED


@pytest.mark.django_db
def test_the_mcp_page_tool(workspace, project, create_user):
    bot = bots.create_bot(workspace, "Claude", created_by=create_user)
    bots.add_to_project(bot, project, 15)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION="Bearer " + bots.issue_token(bot).token)

    error, made = tool(client, "page", action="create", project_id="DOC", name="Notes", description_html="<p>Hi</p>")
    assert not error, made
    error, locked = tool(client, "page", action="update", project_id="DOC", page_id=made["id"], is_locked=True)
    assert not error and locked["is_locked"] is True
    error, message = tool(client, "page", action="update", project_id="DOC", page_id=made["id"], name="Renamed")
    assert error and "locked" in message
    error, message = tool(
        client, "page", action="update", project_id="DOC", page_id=made["id"], description_html="<p>New</p>"
    )
    assert error and "editor" in message
    error, page = tool(client, "page", action="retrieve", project_id="DOC", page_id=made["id"])
    assert not error and page["description_html"] == "<p>Hi</p>"
