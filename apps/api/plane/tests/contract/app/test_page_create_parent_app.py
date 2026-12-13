# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""A new page's parent must be a page of the same project, as when the parent changes later."""

import pytest
from rest_framework import status

from plane.db.models import Page, Project, ProjectMember, ProjectPage

pytestmark = pytest.mark.contract


def make_project(workspace, user, identifier):
    project = Project.objects.create(name=identifier, identifier=identifier, workspace=workspace, created_by=user)
    ProjectMember.objects.create(project=project, member=user, role=20, is_active=True)
    return project


def make_page(workspace, project, user, name):
    page = Page.objects.create(workspace=workspace, owned_by=user, access=Page.PUBLIC_ACCESS, name=name)
    ProjectPage.objects.create(workspace=workspace, project=project, page=page)
    return page


@pytest.mark.django_db
def test_the_parent_comes_from_the_same_project(session_client, workspace, create_user):
    home, other = make_project(workspace, create_user, "HOM"), make_project(workspace, create_user, "OTH")
    url = f"/api/workspaces/{workspace.slug}/projects/{home.id}/pages/"
    foreign = make_page(workspace, other, create_user, "Elsewhere")
    sibling = make_page(workspace, home, create_user, "Here")

    for parent in (str(foreign.id), "not-a-page"):
        response = session_client.post(url, {"name": "Child", "parent": parent}, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST, parent
    assert not Page.objects.filter(name="Child").exists()

    # the list and the answer hold top-level pages only, so the made sub-page is checked in the table
    response = session_client.post(url, {"name": "Child", "parent": str(sibling.id)}, format="json")
    assert response.status_code != status.HTTP_400_BAD_REQUEST, response.data
    assert str(Page.objects.get(name="Child").parent_id) == str(sibling.id)
