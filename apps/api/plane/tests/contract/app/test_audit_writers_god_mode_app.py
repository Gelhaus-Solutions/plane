# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""God mode's audit writers (E14, PLANE-148): users, instance admins, workspaces and memberships."""

import uuid

import pytest
from django.utils import timezone

from plane.db.models import AuditEvent, Project, ProjectMember, User, WorkspaceMember
from plane.license.models import Instance, InstanceAdmin

pytestmark = pytest.mark.contract


@pytest.fixture
def god(db, create_user):
    instance = Instance.objects.create(
        instance_name="Test",
        instance_id=str(uuid.uuid4()),
        current_version="1.0.0",
        last_checked_at=timezone.now(),
        is_setup_done=True,
    )
    return InstanceAdmin.objects.create(instance=instance, user=create_user, role=20)


@pytest.fixture
def person(db):
    return User.objects.create(email="person@plane.so", username="person", is_email_verified=True)


def events(action):
    return list(AuditEvent.objects.filter(action=action).order_by("created_at"))


@pytest.mark.django_db
def test_god_mode_creating_a_user_is_recorded_without_the_password(session_client, god):
    response = session_client.post(
        "/api/instances/users/",
        {"email": "new@plane.so", "password": "Sup3r-secret-pass!word", "skip_onboarding": True},
        format="json",
    )
    assert response.status_code == 201, response.data

    (event,) = events("user.created")
    assert (event.actor_id, event.target_label, event.after) == (
        god.user_id,
        "new@plane.so",
        {"password_set": True, "skip_onboarding": True},
    )
    assert "secret" not in str(event.after)


@pytest.mark.django_db
def test_promoting_and_demoting_an_instance_admin_are_recorded(session_client, god, person):
    assert session_client.post("/api/instances/admins/", {"email": person.email}, format="json").status_code == 201
    assert session_client.post("/api/instances/admins/", {"email": person.email}, format="json").status_code == 200
    promoted = InstanceAdmin.objects.get(user=person)

    assert session_client.delete(f"/api/instances/admins/{promoted.id}/").status_code == 204

    (up,) = events("instance_admin.promoted")
    assert (up.target_id, up.target_label) == (str(promoted.id), person.email)
    (down,) = events("instance_admin.demoted")
    assert (down.target_id, down.target_label) == (str(promoted.id), person.email)


@pytest.mark.django_db
def test_god_mode_creating_a_workspace_is_recorded(session_client, god):
    response = session_client.post("/api/instances/workspaces/", {"name": "Fresh", "slug": "fresh"}, format="json")
    assert response.status_code == 201, response.data

    (event,) = events("workspace.created")
    assert (event.workspace_id, event.target_label, event.actor_id) == (
        uuid.UUID(str(response.data["id"])),
        "fresh",
        god.user_id,
    )


@pytest.mark.django_db
def test_god_mode_memberships_are_recorded(session_client, god, workspace, person):
    project = Project.objects.create(name="One", identifier="ONE", workspace=workspace)
    ProjectMember.objects.create(project=project, member=god.user, role=20, is_active=True)
    base = f"/api/instances/users/{person.id}"

    added = session_client.post(f"{base}/workspaces/", {"workspace_id": str(workspace.id), "role": 15}, format="json")
    assert added.status_code == 201, added.data
    assert session_client.patch(f"{base}/workspaces/{workspace.id}/", {"role": 15}, format="json").status_code == 200
    assert session_client.patch(f"{base}/workspaces/{workspace.id}/", {"role": 20}, format="json").status_code == 200
    joined = session_client.post(f"{base}/projects/", {"project_ids": [str(project.id)], "role": 20}, format="json")
    assert joined.status_code == 200, joined.data
    assert session_client.patch(f"{base}/projects/{project.id}/", {"role": 20}, format="json").status_code == 200
    assert session_client.delete(f"{base}/projects/{project.id}/").status_code == 204
    assert session_client.delete(f"{base}/workspaces/{workspace.id}/").status_code == 204

    (workspace_added,) = events("workspace_member.added")
    assert (workspace_added.target_label, workspace_added.after) == (person.email, {"role": 15})
    (changed,) = events("workspace_member.role_changed")
    assert (changed.before, changed.after) == ({"role": 15}, {"role": 20})
    (project_added,) = events("project_member.added")
    assert (project_added.workspace_id, project_added.target_label, project_added.after) == (
        workspace.id,
        person.email,
        {"role": 20},
    )
    assert events("project_member.role_changed") == []
    (project_removed,) = events("project_member.removed")
    assert project_removed.before == {"role": 20}
    (workspace_removed,) = events("workspace_member.removed")
    assert workspace_removed.before == {"role": 20}


@pytest.mark.django_db
def test_a_project_role_set_again_through_god_mode_is_a_role_change(session_client, god, workspace, person):
    project = Project.objects.create(name="One", identifier="ONE", workspace=workspace)
    ProjectMember.objects.create(project=project, member=god.user, role=20, is_active=True)
    WorkspaceMember.objects.create(workspace=workspace, member=person, role=15)
    url = f"/api/instances/users/{person.id}/projects/"

    assert session_client.post(url, {"project_ids": [str(project.id)], "role": 5}, format="json").status_code == 200
    assert session_client.post(url, {"project_ids": [str(project.id)], "role": 5}, format="json").status_code == 200
    assert session_client.post(url, {"project_ids": [str(project.id)], "role": 15}, format="json").status_code == 200

    assert len(events("project_member.added")) == 1
    (changed,) = events("project_member.role_changed")
    assert (changed.before, changed.after) == ({"role": 5}, {"role": 15})
