# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.
# ruff: noqa: F811

"""Markdown input (E31): description_markdown and comment_markdown arrive as HTML."""

import pytest
from rest_framework import status

from plane.db.models import Issue, IssueComment, Project, ProjectMember
from plane.tests.contract.api.test_mcp import bot, bot_client, tool  # noqa: F401
from plane.utils import bots
from plane.utils.markdown_input import to_html

pytestmark = pytest.mark.contract

NOTES = "# Plan\n\nFirst **bold** step.\n\n- one\n- two\n\n`code` and [a link](https://example.com)"


@pytest.fixture
def project(db, workspace, create_user, bot):
    project = Project.objects.create(name="Markdown", identifier="MKD", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    bots.add_to_project(bot, project, 15)
    return project


@pytest.fixture
def items_url(workspace, project):
    return f"/api/v1/workspaces/{workspace.slug}/projects/{project.id}/work-items/"


def test_markdown_becomes_html_and_raw_html_stays_text():
    html = to_html(NOTES)
    assert "<h1>Plan</h1>" in html
    assert "<strong>bold</strong>" in html
    assert "<ul>" in html and "<li>one</li>" in html
    assert '<a href="https://example.com">a link</a>' in html
    assert to_html("<script>x</script>") == "<p>&lt;script&gt;x&lt;/script&gt;</p>"
    assert "<a" not in to_html("[bad](javascript:alert(1))")


class TestWorkItem:
    @pytest.mark.django_db
    def test_a_create_takes_a_markdown_description(self, api_key_client, items_url):
        response = api_key_client.post(items_url, {"name": "Notes", "description_markdown": NOTES}, format="json")
        assert response.status_code == status.HTTP_201_CREATED, response.content
        stored = Issue.objects.get(pk=response.json()["id"]).description_html
        assert "<h1>Plan</h1>" in stored and "<li>two</li>" in stored
        assert "description_markdown" not in response.json()

    @pytest.mark.django_db
    def test_an_update_takes_one_too(self, api_key_client, project, items_url):
        issue = Issue.objects.create(name="Notes", project=project)
        response = api_key_client.patch(
            f"{items_url}{issue.id}/", {"description_markdown": "Done **now**"}, format="json"
        )
        assert response.status_code == status.HTTP_200_OK, response.content
        issue.refresh_from_db()
        assert "<strong>now</strong>" in issue.description_html

    @pytest.mark.django_db
    def test_markdown_and_html_together_are_refused(self, api_key_client, project, items_url):
        response = api_key_client.post(
            items_url,
            {"name": "Both", "description_markdown": "text", "description_html": "<p>text</p>"},
            format="json",
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "not both" in response.json()["description_markdown"]
        assert not Issue.objects.filter(project=project).exists()

    @pytest.mark.django_db
    def test_markdown_that_is_not_text_is_refused(self, api_key_client, items_url):
        response = api_key_client.post(items_url, {"name": "Odd", "description_markdown": ["a"]}, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "description_markdown" in response.json()


class TestComment:
    @pytest.mark.django_db
    def test_a_comment_takes_markdown_on_create_and_update(self, api_key_client, workspace, project):
        issue = Issue.objects.create(name="Discuss", project=project)
        url = f"/api/v1/workspaces/{workspace.slug}/projects/{project.id}/work-items/{issue.id}/comments/"

        created = api_key_client.post(url, {"comment_markdown": "Looks *good*"}, format="json")
        assert created.status_code == status.HTTP_201_CREATED, created.content
        comment = IssueComment.objects.get(pk=created.json()["id"])
        assert "<em>good</em>" in comment.comment_html

        edited = api_key_client.patch(f"{url}{comment.id}/", {"comment_markdown": "Now **great**"}, format="json")
        assert edited.status_code == status.HTTP_200_OK, edited.content
        comment.refresh_from_db()
        assert "<strong>great</strong>" in comment.comment_html

    @pytest.mark.django_db
    def test_a_comment_with_both_is_refused(self, api_key_client, workspace, project):
        issue = Issue.objects.create(name="Discuss", project=project)
        url = f"/api/v1/workspaces/{workspace.slug}/projects/{project.id}/work-items/{issue.id}/comments/"
        response = api_key_client.post(url, {"comment_markdown": "a", "comment_html": "<p>a</p>"}, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert not IssueComment.objects.filter(issue=issue).exists()


class TestMcp:
    @pytest.mark.django_db
    def test_a_create_and_a_comment_take_markdown(self, bot_client, project):
        error, item = tool(
            bot_client,
            "workitem",
            action="create",
            project_id=str(project.id),
            name="Notes",
            description_markdown=NOTES,
        )
        assert not error, item
        assert "<h1>Plan</h1>" in Issue.objects.get(pk=item["id"]).description_html

        error, comment = tool(
            bot_client,
            "workitem_comment",
            action="create",
            project_id=str(project.id),
            workitem_id=item["id"],
            comment_markdown="Seen **twice**",
        )
        assert not error, comment
        assert "<strong>twice</strong>" in IssueComment.objects.get(pk=comment["id"]).comment_html

    @pytest.mark.django_db
    def test_a_comment_needs_some_text(self, bot_client, project):
        issue = Issue.objects.create(name="Discuss", project=project)
        error, message = tool(
            bot_client, "workitem_comment", action="create", project_id=str(project.id), workitem_id=str(issue.id)
        )
        assert error and "comment_markdown" in message
