# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""One workspace in God mode (E03 PLANE-59, E05 PLANE-78): members and projects, a new owner, /mcp on or off."""

import uuid

import pytest
from django.utils import timezone

from plane.db.models import Project, ProjectMember, User, WorkspaceMember
from plane.license.models import Instance, InstanceAdmin
from plane.utils import bots

pytestmark = pytest.mark.contract


@pytest.fixture
def instance(db):
    return Instance.objects.create(
        instance_name="Test",
        instance_id=str(uuid.uuid4()),
        current_version="1.0.0",
        last_checked_at=timezone.now(),
        is_setup_done=True,
    )


@pytest.fixture
def god(instance, create_user):
    return InstanceAdmin.objects.create(instance=instance, user=create_user, role=20)


def detail(workspace):
    return f"/api/instances/workspaces/{workspace.id}/"


def switch(client, workspace, body):
    return client.patch(detail(workspace), body, format="json")


@pytest.mark.django_db
def test_god_mode_switches_it_and_nobody_else_can(session_client, workspace, create_user, instance):
    assert switch(session_client, workspace, {"mcp_enabled": False}).status_code == 403
    workspace.refresh_from_db()
    assert workspace.mcp_enabled is True

    InstanceAdmin.objects.create(instance=instance, user=create_user, role=20)
    response = switch(session_client, workspace, {"mcp_enabled": False})
    assert response.status_code == 200, response.data
    assert response.data["mcp_enabled"] is False
    workspace.refresh_from_db()
    assert workspace.mcp_enabled is False

    assert switch(session_client, workspace, {"mcp_enabled": "no"}).status_code == 400
    assert switch(session_client, workspace, {"mcp_enabled": True, "name": "Renamed"}).status_code == 400
    workspace.refresh_from_db()
    assert (workspace.mcp_enabled, workspace.name) == (False, "Test Workspace")
    missing = session_client.patch(f"/api/instances/workspaces/{uuid.uuid4()}/", {"mcp_enabled": True}, format="json")
    assert missing.status_code == 404
    listed = session_client.get("/api/instances/workspaces/").data["results"]
    assert [row["mcp_enabled"] for row in listed] == [False]


@pytest.mark.django_db
def test_a_workspace_with_its_members_and_projects(session_client, god, workspace, create_user):
    person = User.objects.create(email="person@plane.so", username="person", display_name="person")
    WorkspaceMember.objects.create(workspace=workspace, member=person, role=15, is_active=False)
    project = Project.objects.create(name="Shared", identifier="SHR", workspace=workspace)
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    ProjectMember.objects.create(project=project, member=person, role=15, is_active=False)

    response = session_client.get(detail(workspace))
    assert response.status_code == 200, response.data
    assert response.data["slug"] == workspace.slug
    assert [(row["email"], row["role"], row["is_active"]) for row in response.data["members"]] == [
        ("test@plane.so", 20, True),
        ("person@plane.so", 15, False),
    ]
    assert [(row["identifier"], row["total_members"]) for row in response.data["projects"]] == [("SHR", 1)]
    assert session_client.get(f"/api/instances/workspaces/{uuid.uuid4()}/").status_code == 404


@pytest.mark.django_db
def test_ownership_moves_to_an_active_member_who_becomes_admin(session_client, god, workspace, create_user):
    person = User.objects.create(email="person@plane.so", username="person")
    WorkspaceMember.objects.create(workspace=workspace, member=person, role=5)
    outsider = User.objects.create(email="outsider@plane.so", username="outsider")
    bot = bots.create_bot(workspace, "Claude", created_by=create_user)

    for refused in (outsider.id, bot.user_id, "not-an-id"):
        assert switch(session_client, workspace, {"owner_id": str(refused)}).status_code == 400
    response = switch(session_client, workspace, {"owner_id": str(person.id)})
    assert response.status_code == 200, response.data
    workspace.refresh_from_db()
    assert workspace.owner_id == person.id
    assert WorkspaceMember.objects.get(workspace=workspace, member=person).role == 20
