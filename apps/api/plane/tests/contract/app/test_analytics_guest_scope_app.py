# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Analytics leaves out a project where the viewer is a guest who sees only the items it created."""

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import Issue, Project, ProjectMember, State, User, WorkspaceMember

pytestmark = pytest.mark.contract


@pytest.mark.django_db
def test_a_restricted_guest_project_is_not_counted(workspace, create_user):
    viewer = User.objects.create(email="viewer@plane.so", username="viewer")
    WorkspaceMember.objects.create(workspace=workspace, member=viewer, role=15)
    counted = {}
    for identifier, role in (("HOM", 15), ("CLI", 5)):
        project = Project.objects.create(
            name=identifier, identifier=identifier, workspace=workspace, created_by=create_user
        )
        ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
        ProjectMember.objects.create(project=project, member=viewer, role=role, is_active=True)
        backlog = State.objects.create(name="Backlog", group="backlog", project=project, workspace=workspace)
        for number in range(2 if identifier == "CLI" else 1):
            Issue.objects.create(name=f"{identifier} {number}", project=project, state=backlog, created_by=create_user)
        counted[identifier] = project
    client = APIClient()
    client.force_authenticate(user=viewer)
    url = f"/api/workspaces/{workspace.slug}/analytics/insights/"

    response = client.get(url, {"tab": "overview"})
    assert response.status_code == status.HTTP_200_OK, response.data
    assert response.data["tiles"]["open"] == {"value": 1, "projects": 1}
    only_client = client.get(url, {"tab": "overview", "project_ids": str(counted["CLI"].id)})
    assert only_client.data["tiles"]["open"]["value"] == 0
