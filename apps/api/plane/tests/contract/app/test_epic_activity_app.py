# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""An epic's lead, wave and size (E11) leave an activity entry when they are set, changed or cleared."""

import json
from unittest import mock

import pytest
from django.utils import timezone
from rest_framework import status

from plane.bgtasks.issue_activities_task import issue_activity
from plane.db.models import (
    EpicWave,
    Issue,
    IssueActivity,
    IssueAssignee,
    Project,
    ProjectMember,
    State,
    User,
    WorkspaceMember,
)
from plane.utils.state_groups import default_states

pytestmark = pytest.mark.contract

FIELDS = ("lead", "wave", "size")


@pytest.fixture
def project(db, workspace, create_user):
    project = Project.objects.create(name="Epics", identifier="EAC", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    State.objects.bulk_create(default_states(project))
    return project


@pytest.fixture
def activity():
    """The view's tasks run at once, so the entries exist when the request returns."""
    with mock.patch("plane.app.views.epic.base.issue_activity") as patched:
        patched.delay.side_effect = lambda **kwargs: issue_activity(**kwargs)
        yield patched


def base(workspace, project):
    return f"/api/workspaces/{workspace.slug}/projects/{project.id}"


def entries(issue_id):
    return list(
        IssueActivity.objects.filter(issue_id=issue_id, field__in=FIELDS)
        .order_by("created_at")
        .values_list("field", "verb", "old_value", "new_value")
    )


@pytest.mark.django_db
def test_setting_changing_and_clearing_leave_one_entry_each(activity, session_client, workspace, project, create_user):
    create_user.refresh_from_db()
    w1 = EpicWave.objects.create(project=project, code="W1")
    w2 = EpicWave.objects.create(project=project, code="W2")
    made = session_client.post(
        f"{base(workspace, project)}/epics/", {"name": "E07", "wave_id": str(w1.id)}, format="json"
    )
    assert made.status_code == status.HTTP_201_CREATED, made.data
    url = f"{base(workspace, project)}/epics/{made.data['id']}/"
    assert entries(made.data["id"]) == [("wave", "updated", "", "W1")]

    session_client.patch(url, {"wave_id": str(w2.id), "size": "XL", "lead_id": str(create_user.id)}, format="json")
    session_client.patch(url, {"wave_id": str(w2.id), "size": "XL"}, format="json")
    session_client.patch(url, {"wave_id": None, "size": None}, format="json")

    assert sorted(entries(made.data["id"])[1:4]) == [
        ("lead", "updated", "", create_user.display_name),
        ("size", "updated", "", "XL"),
        ("wave", "updated", "W1", "W2"),
    ]
    assert sorted(entries(made.data["id"])[4:]) == [("size", "removed", "XL", ""), ("wave", "removed", "W2", "")]


@pytest.mark.django_db
def test_convert_records_the_lead_it_takes(activity, session_client, workspace, project, create_user):
    create_user.refresh_from_db()
    item = Issue.objects.create(name="E11 Epics", project=project)
    IssueAssignee.objects.create(issue=item, assignee=create_user, project=project)
    response = session_client.post(
        f"{base(workspace, project)}/epics/convert/", {"issue_id": str(item.id)}, format="json"
    )
    assert response.status_code == status.HTTP_200_OK
    assert entries(item.id) == [("lead", "updated", "", create_user.display_name)]


@pytest.mark.django_db
def test_deleting_a_wave_records_its_removal_on_each_epic(activity, session_client, workspace, project):
    wave = EpicWave.objects.create(project=project, code="W3")
    made = session_client.post(
        f"{base(workspace, project)}/epics/", {"name": "E12", "wave_id": str(wave.id)}, format="json"
    )
    response = session_client.delete(f"{base(workspace, project)}/epic-waves/{wave.id}/")
    assert response.status_code == status.HTTP_204_NO_CONTENT
    assert entries(made.data["id"])[-1] == ("wave", "removed", "W3", "")


@pytest.mark.django_db
def test_a_lead_or_wave_from_outside_the_project_is_not_recorded(workspace, project, create_user):
    bystander = User.objects.create(email="bystander@plane.so", username="bystander", display_name="bystander-name")
    WorkspaceMember.objects.create(workspace=workspace, member=bystander, role=15)
    other = Project.objects.create(name="Other", identifier="OTX", workspace=workspace, created_by=create_user)
    foreign_wave = EpicWave.objects.create(project=other, code="W9")
    epic = Issue.objects.create(name="E13", project=project)
    issue_activity(
        type="epic.activity.updated",
        requested_data=json.dumps({"lead_id": str(bystander.id), "wave_id": str(foreign_wave.id), "size": "S"}),
        current_instance=json.dumps({"lead_id": None, "wave_id": None, "size": None}),
        issue_id=str(epic.id),
        actor_id=str(create_user.id),
        project_id=str(project.id),
        epoch=int(timezone.now().timestamp()),
    )
    assert entries(epic.id) == [("size", "updated", "", "S")]
