# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Work item lists carry how many of each item's sub-items are done, for the ring on rows and cards (E27)."""

import pytest
from rest_framework import status

from plane.db.models import Issue, Project, ProjectMember, State


@pytest.fixture
def project(db, workspace, create_user):
    project = Project.objects.create(name="Sub items", identifier="SUBI", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    return project


@pytest.fixture
def parent(db, workspace, project, create_user):
    todo = State.objects.create(name="Todo", group="unstarted", project=project, workspace=workspace)
    done = State.objects.create(name="Done", group="completed", project=project, workspace=workspace)
    cancelled = State.objects.create(name="Dropped", group="cancelled", project=project, workspace=workspace)

    def make(name, state, parent=None):
        return Issue.objects.create(
            name=name, state=state, parent=parent, project=project, workspace=workspace, created_by=create_user
        )

    parent = make("parent", todo)
    for name, state in (("a", done), ("b", done), ("c", todo), ("d", cancelled)):
        make(name, state, parent)
    make("lonely", todo)
    return parent


def rows(data):
    """The items of a list response, flat or grouped."""
    results = data["results"] if isinstance(data, dict) else data
    if isinstance(results, list):
        return results
    out = []
    for group in results.values():
        out.extend(group["results"] if isinstance(group, dict) else group)
    return out


def by_name(data):
    return {item["name"]: item for item in rows(data)}


@pytest.mark.contract
class TestIssueListSubItems:
    @pytest.mark.django_db
    def test_project_list_counts_done_sub_items(self, session_client, workspace, project, parent):
        response = session_client.get(f"/api/workspaces/{workspace.slug}/projects/{project.id}/issues/")
        assert response.status_code == status.HTTP_200_OK, response.data
        items = by_name(response.data)
        assert items["parent"]["sub_issues_count"] == 4
        assert items["parent"]["completed_sub_issues_count"] == 2
        assert items["lonely"]["completed_sub_issues_count"] == 0

    @pytest.mark.django_db
    def test_grouped_list_counts_done_sub_items(self, session_client, workspace, project, parent):
        response = session_client.get(
            f"/api/workspaces/{workspace.slug}/projects/{project.id}/issues/", {"group_by": "state_id"}
        )
        assert response.status_code == status.HTTP_200_OK, response.data
        assert by_name(response.data)["parent"]["completed_sub_issues_count"] == 2

    @pytest.mark.django_db
    def test_workspace_list_counts_done_sub_items(self, session_client, workspace, project, parent):
        response = session_client.get(f"/api/workspaces/{workspace.slug}/issues/")
        assert response.status_code == status.HTTP_200_OK, response.data
        items = by_name(response.data)
        assert items["parent"]["completed_sub_issues_count"] == 2
        assert items["lonely"]["completed_sub_issues_count"] == 0
