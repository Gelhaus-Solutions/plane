# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The audit log's workspace and project writers (E14, PLANE-148): creating and updating a workspace, additions to a
workspace or project."""

import pytest
from rest_framework.test import APIClient

from plane.db.models import AuditEvent, Project, ProjectMember, User, Workspace, WorkspaceMember, WorkspaceMemberInvite

pytestmark = pytest.mark.contract


@pytest.fixture
def person(db):
    return User.objects.create(email="person@plane.so", username="person")


def events(action):
    return list(AuditEvent.objects.filter(action=action).order_by("created_at"))


@pytest.mark.django_db
def test_the_app_creating_a_workspace_is_recorded(session_client, create_user, monkeypatch):
    monkeypatch.setattr("plane.app.views.workspace.base.workspace_seed.delay", lambda *args: None)
    response = session_client.post("/api/workspaces/", {"name": "Mine", "slug": "mine"}, format="json")
    assert response.status_code == 201, response.data

    (event,) = events("workspace.created")
    assert (event.workspace_id, event.target_label) == (Workspace.objects.get(slug="mine").id, "mine")


@pytest.mark.django_db
def test_the_workspace_put_path_is_recorded_like_a_patch(session_client, workspace):
    response = session_client.put(
        f"/api/workspaces/{workspace.slug}/", {"name": "Put name", "slug": workspace.slug}, format="json"
    )
    assert response.status_code == 200, response.data

    (event,) = events("workspace.updated")
    assert (event.before, event.after) == ({"name": "Test Workspace"}, {"name": "Put name"})


@pytest.mark.django_db
def test_adding_a_project_member_in_the_app_is_recorded(session_client, workspace, create_user, person):
    project = Project.objects.create(name="One", identifier="ONE", workspace=workspace)
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    WorkspaceMember.objects.create(workspace=workspace, member=person, role=15)

    response = session_client.post(
        f"/api/workspaces/{workspace.slug}/projects/{project.id}/members/",
        {"members": [{"member_id": str(person.id), "role": 15}]},
        format="json",
    )
    assert response.status_code == 201, response.data

    (event,) = events("project_member.added")
    assert (event.workspace_id, event.target_label, event.after) == (workspace.id, person.email, {"role": 15})


@pytest.mark.django_db
def test_accepting_a_workspace_invitation_is_recorded(workspace, person):
    invite = WorkspaceMemberInvite.objects.create(workspace=workspace, email=person.email, token="invite-token", role=5)
    client = APIClient()
    client.force_authenticate(user=person)

    response = client.post(
        f"/api/workspaces/{workspace.slug}/invitations/{invite.id}/join/",
        {"token": "invite-token", "accepted": True},
        format="json",
    )
    assert response.status_code == 200, response.data

    (event,) = events("workspace_member.added")
    assert (event.actor_id, event.target_label, event.after) == (
        person.id,
        person.email,
        {"role": 5, "via": "invitation"},
    )
