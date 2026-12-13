# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Work item search (PLANE-248): a key names one item; otherwise title, description and comment matches, best first."""

import pytest
from rest_framework import status

from plane.db.models import Issue, IssueComment, Project, ProjectMember

pytestmark = pytest.mark.contract


def make_project(workspace, user, identifier):
    project = Project.objects.create(name=identifier, identifier=identifier, workspace=workspace, created_by=user)
    ProjectMember.objects.create(project=project, member=user, role=20, is_active=True)
    return project


@pytest.fixture
def items(db, workspace, create_user):
    project = make_project(workspace, create_user, "SRC")
    titled = Issue.objects.create(name="Vault upgrade", project=project)
    described = Issue.objects.create(name="Rotate", project=project, description_html="<p>needs the vault token</p>")
    commented = Issue.objects.create(name="Other", project=project)
    IssueComment.objects.create(
        issue=commented, project=project, actor=create_user, comment_html="<p>vault is sealed</p>"
    )
    unrelated = Issue.objects.create(name="Unrelated", project=project)
    elsewhere = Issue.objects.create(name="Elsewhere", project=make_project(workspace, create_user, "OTH"))
    return {
        "titled": titled,
        "described": described,
        "commented": commented,
        "unrelated": unrelated,
        "elsewhere": elsewhere,
    }


def search(client, workspace, query, **params):
    return client.get(f"/api/v1/workspaces/{workspace.slug}/work-items/search/", {"search": query, **params})


class TestSearch:
    @pytest.mark.django_db
    def test_title_then_description_then_comments(self, api_key_client, workspace, items):
        response = search(api_key_client, workspace, "vault")
        assert response.status_code == status.HTTP_200_OK, response.content
        assert [row["name"] for row in response.data["issues"]] == ["Vault upgrade", "Rotate", "Other"]

    @pytest.mark.django_db
    def test_a_key_names_one_work_item(self, api_key_client, workspace, items):
        first = items["titled"]
        first.refresh_from_db()
        response = search(api_key_client, workspace, f"src-{first.sequence_id}")
        assert [row["id"] for row in response.data["issues"]] == [first.id]

    @pytest.mark.django_db
    def test_the_limit(self, api_key_client, workspace, items):
        assert len(search(api_key_client, workspace, "vault", limit=2).data["issues"]) == 2
        assert search(api_key_client, workspace, "vault", limit="many").status_code == status.HTTP_400_BAD_REQUEST
