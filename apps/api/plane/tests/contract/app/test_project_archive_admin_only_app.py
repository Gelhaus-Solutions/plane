# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Archiving and restoring a project is for its admins, as on the screen."""

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import Project, ProjectMember, WorkspaceMember
from plane.tests.factories import UserFactory

pytestmark = [pytest.mark.contract, pytest.mark.django_db]


@pytest.mark.parametrize("archived_at", [None, timezone.now()])
def test_a_project_member_changes_nothing(workspace, archived_at):
    project = Project.objects.create(name="Kept", identifier="KEPT", workspace=workspace, archived_at=archived_at)
    member = UserFactory()
    WorkspaceMember.objects.create(workspace=workspace, member=member, role=15)
    ProjectMember.objects.create(project=project, member=member, role=15)
    client = APIClient()
    client.force_authenticate(user=member)
    url = f"/api/workspaces/{workspace.slug}/projects/{project.id}/archive/"

    response = client.delete(url) if archived_at else client.post(url)

    assert response.status_code == status.HTTP_403_FORBIDDEN
    project.refresh_from_db()
    assert project.archived_at == archived_at
