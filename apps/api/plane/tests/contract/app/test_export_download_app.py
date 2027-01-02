# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""An export is downloaded through the API, by the person who made it, while they may still see what is in it."""

from datetime import timedelta
from unittest.mock import patch

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import ExporterHistory, Project, ProjectMember, WorkspaceMember
from plane.tests.factories import UserFactory

pytestmark = [pytest.mark.contract, pytest.mark.django_db]

FILE_LINK = "https://files.example.com/export.zip?signature=short"


@pytest.fixture
def project(workspace):
    return Project.objects.create(name="Exported", identifier="EXP", workspace=workspace)


@pytest.fixture
def exporting(workspace, project):
    person = UserFactory()
    WorkspaceMember.objects.create(workspace=workspace, member=person, role=15)
    ProjectMember.objects.create(project=project, member=person, role=15)
    return person


@pytest.fixture
def export(workspace, project, exporting):
    return ExporterHistory.objects.create(
        workspace=workspace,
        project=[project.id],
        initiated_by=exporting,
        provider="csv",
        type="issue_exports",
        status="completed",
        key=f"{workspace.id}/export.zip",
        url="https://files.example.com/export.zip?signature=long",
    )


def client_for(user=None):
    client = APIClient()
    if user:
        client.force_authenticate(user=user)
    return client


def download(client, export):
    with patch("plane.app.views.exporter.base.S3Storage") as storage:
        storage.return_value.generate_presigned_url.return_value = FILE_LINK
        response = client.get(f"/api/workspaces/{export.workspace.slug}/export-issues/{export.id}/download/")
    if response.status_code == status.HTTP_302_FOUND:
        assert response.url == FILE_LINK
        assert storage.return_value.generate_presigned_url.call_args.kwargs["expiration"] <= 60
    return response.status_code


def test_the_person_who_made_it_gets_the_file(exporting, export):
    assert download(client_for(exporting), export) == status.HTTP_302_FOUND


def test_the_list_gives_the_route_and_not_a_link_to_the_file(exporting, export):
    response = client_for(exporting).get(
        f"/api/workspaces/{export.workspace.slug}/export-issues/?per_page=10&cursor=10:0:0"
    )

    (row,) = response.data["results"]
    assert row["url"].endswith(f"/export-issues/{export.id}/download/")
    assert "files.example.com" not in response.content.decode()


def test_nobody_else_gets_it(create_user, export):
    assert download(client_for(), export) in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)
    assert download(client_for(create_user), export) == status.HTTP_404_NOT_FOUND


@pytest.mark.parametrize("model", [ProjectMember, WorkspaceMember])
def test_not_after_leaving_the_project_or_the_workspace(exporting, export, model):
    model.objects.filter(member=exporting).update(is_active=False)

    assert download(client_for(exporting), export) == status.HTTP_403_FORBIDDEN


def test_not_with_only_ones_own_items_left_to_see(exporting, export, project):
    ProjectMember.objects.filter(member=exporting).update(role=5)
    assert download(client_for(exporting), export) == status.HTTP_403_FORBIDDEN

    # Made while that was already so, the file holds nothing else
    ExporterHistory.objects.filter(pk=export.pk).update(filters={"own_items_only": [str(project.id)]})
    assert download(client_for(exporting), export) == status.HTTP_302_FOUND


def test_not_after_seven_days(exporting, export):
    ExporterHistory.objects.filter(pk=export.pk).update(created_at=timezone.now() - timedelta(days=7, minutes=1))

    assert download(client_for(exporting), export) == status.HTTP_404_NOT_FOUND
