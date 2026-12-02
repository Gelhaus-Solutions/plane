# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""HTML the external API takes: escaped markup is refused, and comments are sanitized like descriptions."""

import pytest
from rest_framework import status

from plane.db.models import IssueComment, Project, ProjectMember
from plane.utils.content_validator import escaped_html_error

pytestmark = pytest.mark.contract

ESCAPED = "&lt;p&gt;First line&lt;/p&gt;&lt;p&gt;Second&lt;/p&gt;"


@pytest.fixture
def project(db, workspace, create_user):
    project = Project.objects.create(name="Html", identifier="HTM", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    return project


@pytest.fixture
def items_url(workspace, project):
    return f"/api/v1/workspaces/{workspace.slug}/projects/{project.id}/work-items/"


@pytest.fixture
def comments_url(api_key_client, items_url):
    response = api_key_client.post(items_url, {"name": "Words"}, format="json")
    assert response.status_code == status.HTTP_201_CREATED, response.content
    return f"{items_url}{response.json()['id']}/comments/"


class TestEscapedHtml:
    def test_what_counts_as_escaped(self):
        assert "send the tags themselves" in escaped_html_error("description_html", ESCAPED)
        assert escaped_html_error("comment_html", "  &lt;br/&gt;") is not None
        assert escaped_html_error("comment_html", "&lt;pre&gt;x&lt;/pre&gt;") is not None
        assert escaped_html_error("comment_html", "<p>Use &lt;div&gt; here</p>") is None
        assert escaped_html_error("comment_html", "x &lt; 3 and &lt;y&gt;") is None
        assert escaped_html_error("comment_html", "&lt;paragraph&gt;") is None
        assert escaped_html_error("comment_html", None) is None

    @pytest.mark.django_db
    def test_a_work_item_with_an_escaped_description_is_refused(self, api_key_client, items_url):
        response = api_key_client.post(items_url, {"name": "Words", "description_html": ESCAPED}, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "escaped HTML" in str(response.json())

    @pytest.mark.django_db
    def test_an_escaped_comment_is_refused(self, api_key_client, comments_url):
        response = api_key_client.post(comments_url, {"comment_html": ESCAPED}, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "escaped HTML" in str(response.json())
        assert not IssueComment.objects.exists()


class TestCommentSanitizing:
    @pytest.mark.django_db
    def test_a_comment_is_sanitized_on_create_and_update(self, api_key_client, comments_url):
        unsafe = '<p>hi</p><script>alert(1)</script><img src="x.png" onerror="alert(1)">'
        response = api_key_client.post(comments_url, {"comment_html": unsafe}, format="json")
        assert response.status_code == status.HTTP_201_CREATED, response.content
        stored = IssueComment.objects.get(pk=response.json()["id"])
        assert "<p>hi</p>" in stored.comment_html
        assert "script" not in stored.comment_html and "onerror" not in stored.comment_html

        response = api_key_client.patch(
            f"{comments_url}{stored.id}/",
            {"comment_html": '<p>edited</p><a href="javascript:alert(1)">x</a>'},
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK, response.content
        stored.refresh_from_db()
        assert "<p>edited</p>" in stored.comment_html and "javascript:" not in stored.comment_html
