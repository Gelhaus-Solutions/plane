# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""God mode memberships (E03, PLANE-58): add a user to a workspace and many projects, change roles, remove."""

import uuid

import pytest
from django.utils import timezone

from plane.db.models import Project, ProjectMember, ProjectUserProperty, User, WorkspaceMember
from plane.license.models import Instance, InstanceAdmin
from plane.utils import bots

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
def setup(db, workspace, create_user):
    person = User.objects.create(email="person@plane.so", username="person")
    projects = []
    for identifier in ("ONE", "TWO"):
        project = Project.objects.create(name=identifier, identifier=identifier, workspace=workspace)
        ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
        projects.append(project)
    return {"person": person, "projects": projects}


def workspaces_url(user, workspace=None):
    return f"/api/instances/users/{user.id}/workspaces/" + (f"{workspace.id}/" if workspace else "")


def projects_url(user, project=None):
    return f"/api/instances/users/{user.id}/projects/" + (f"{project.id}/" if project else "")


@pytest.mark.django_db
def test_only_an_instance_admin_manages_memberships(session_client, workspace, setup):
    response = session_client.post(
        workspaces_url(setup["person"]), {"workspace_id": str(workspace.id), "role": 15}, format="json"
    )
    assert response.status_code == 403
    assert not WorkspaceMember.objects.filter(member=setup["person"]).exists()


@pytest.mark.django_db
def test_a_workspace_membership_is_added_changed_and_taken_away(session_client, god, workspace, setup):
    person, (one, _) = setup["person"], setup["projects"]
    add = {"workspace_id": str(workspace.id), "role": 15}
    added = session_client.post(workspaces_url(person), add, format="json")
    assert added.status_code == 201, added.data
    assert added.data["role"] == 15 and added.data["slug"] == workspace.slug
    assert session_client.post(workspaces_url(person), add, format="json").status_code == 409

    assert (
        session_client.post(projects_url(person), {"project_ids": [str(one.id)], "role": 15}, format="json").status_code
        == 200
    )
    demoted = session_client.patch(workspaces_url(person, workspace), {"role": 5}, format="json")
    assert demoted.status_code == 200, demoted.data
    assert ProjectMember.objects.get(project=one, member=person).role == 5

    assert session_client.delete(workspaces_url(person, workspace)).status_code == 204
    assert not WorkspaceMember.objects.get(workspace=workspace, member=person).is_active
    assert not ProjectMember.objects.get(project=one, member=person).is_active

    back = session_client.post(workspaces_url(person), {"workspace_id": str(workspace.id), "role": 20}, format="json")
    assert back.status_code == 201 and back.data["role"] == 20
    assert WorkspaceMember.objects.filter(workspace=workspace, member=person).count() == 1


@pytest.mark.django_db
def test_one_user_joins_many_projects_at_once_or_none(session_client, god, workspace, setup):
    person, (one, two) = setup["person"], setup["projects"]
    body = {"project_ids": [str(one.id), str(two.id)], "role": 15}
    assert session_client.post(projects_url(person), body, format="json").status_code == 400  # not in the workspace

    WorkspaceMember.objects.create(workspace=workspace, member=person, role=15)
    partly_missing = {"project_ids": [str(one.id), str(uuid.uuid4())], "role": 15}
    assert session_client.post(projects_url(person), partly_missing, format="json").status_code == 404
    assert not ProjectMember.objects.filter(member=person).exists()

    response = session_client.post(projects_url(person), body, format="json")
    assert response.status_code == 200, response.data
    assert sorted(row["project_id"] for row in response.data["projects"]) == sorted([str(one.id), str(two.id)])
    assert ProjectMember.objects.filter(member=person, is_active=True, role=15).count() == 2
    assert ProjectUserProperty.objects.filter(user=person).count() == 2

    assert session_client.patch(projects_url(person, one), {"role": 5}, format="json").status_code == 200
    assert session_client.delete(projects_url(person, two)).status_code == 204
    assert {(row.project_id, row.role, row.is_active) for row in ProjectMember.objects.filter(member=person)} == {
        (one.id, 5, True),
        (two.id, 15, False),
    }


@pytest.mark.django_db
def test_roles_follow_the_workspace_role_and_nobody_leaves_without_an_admin(
    session_client, god, workspace, create_user, setup
):
    person, (one, _) = setup["person"], setup["projects"]
    WorkspaceMember.objects.create(workspace=workspace, member=person, role=5)
    assert (
        session_client.post(projects_url(person), {"project_ids": [str(one.id)], "role": 15}, format="json").status_code
        == 400
    )
    assert session_client.patch(workspaces_url(person, workspace), {"role": 7}, format="json").status_code == 400

    only_admin = WorkspaceMember.objects.get(workspace=workspace, member=create_user)
    assert session_client.delete(workspaces_url(create_user, workspace)).status_code == 409
    assert session_client.patch(workspaces_url(create_user, workspace), {"role": 15}, format="json").status_code == 409
    only_admin.refresh_from_db()
    assert (only_admin.role, only_admin.is_active) == (20, True)

    WorkspaceMember.objects.filter(workspace=workspace, member=person).update(role=15)
    lonely = Project.objects.create(name="Lonely", identifier="LON", workspace=workspace)
    ProjectMember.objects.create(project=lonely, member=person, role=20, is_active=True)
    assert session_client.patch(projects_url(person, lonely), {"role": 15}, format="json").status_code == 409
    assert session_client.delete(projects_url(person, lonely)).status_code == 409


@pytest.mark.django_db
def test_bots_are_left_to_the_bot_settings(session_client, god, workspace, create_user):
    bot = bots.create_bot(workspace, "Claude", created_by=create_user)
    other = workspace.__class__.objects.create(name="Other", slug="other", owner=create_user)
    response = session_client.post(workspaces_url(bot.user), {"workspace_id": str(other.id), "role": 15}, format="json")
    assert response.status_code == 404
