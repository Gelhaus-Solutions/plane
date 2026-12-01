# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The work brief (E32): one work item with its parent, relations, sub-items, latest comments, links and agent state,
on the public API and as the MCP workitem_brief tool."""

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import (
    APIToken,
    Issue,
    IssueAssignee,
    IssueComment,
    IssueLabel,
    IssueLink,
    IssueRelation,
    Label,
    Project,
    ProjectMember,
    State,
    User,
    WorkspaceMember,
)
from plane.tests.contract.api.test_mcp import tool
from plane.utils.state_groups import default_states

pytestmark = pytest.mark.contract


@pytest.fixture
def project(db, workspace, create_user):
    project = Project.objects.create(name="Brief", identifier="BRF", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    State.objects.bulk_create(default_states(project))
    return project


@pytest.fixture
def item(project, create_user):
    parent = Issue.objects.create(name="Keys epic", project=project)
    item = Issue.objects.create(
        name="Rotate tokens", project=project, parent=parent, description_html="<p>Rotate the keys</p>"
    )
    Issue.objects.create(name="Rotate the bot key", project=project, parent=item)
    blocker = Issue.objects.create(name="Vault upgrade", project=project)
    waiting = Issue.objects.create(name="Retire old keys", project=project)
    IssueRelation.objects.create(issue=item, related_issue=blocker, relation_type="blocked_by", project=project)
    IssueRelation.objects.create(issue=waiting, related_issue=item, relation_type="blocked_by", project=project)
    for number in range(7):
        IssueComment.objects.create(
            issue=item, project=project, actor=create_user, comment_html=f"<p>note {number}</p>"
        )
    IssueLink.objects.create(issue=item, project=project, url="https://example.com/pull/1", title="PR 1")
    label = Label.objects.create(project=project, name="security", color="#f00")
    IssueLabel.objects.create(issue=item, label=label, project=project)
    IssueAssignee.objects.create(issue=item, assignee=create_user, project=project)
    return item


def brief_url(workspace, item, detail=None):
    url = f"/api/v1/workspaces/{workspace.slug}/projects/{item.project_id}/work-items/{item.id}/brief/"
    return url + (f"?detail={detail}" if detail else "")


def key(issue):
    issue.refresh_from_db()
    return f"BRF-{issue.sequence_id}"


class TestWorkBrief:
    @pytest.mark.django_db
    def test_a_concise_brief(self, api_key_client, workspace, item, create_user):
        response = api_key_client.get(brief_url(workspace, item))
        assert response.status_code == status.HTTP_200_OK, response.content
        brief = response.json()
        assert brief["key"] == key(item) and brief["detail"] == "concise"
        assert brief["description"] == "Rotate the keys"
        assert brief["parent"]["name"] == "Keys epic"
        assert brief["labels"] == ["security"]
        assert [person["id"] for person in brief["assignees"]] == [str(create_user.id)]
        assert sorted((r["relation"], r["name"]) for r in brief["relations"]) == [
            ("blocked_by", "Vault upgrade"),
            ("blocking", "Retire old keys"),
        ]
        assert brief["sub_items"] == {"total": 1, "open": 1}
        assert brief["comments"]["total"] == 7
        assert [c["text"] for c in brief["comments"]["latest"]] == [f"note {n}" for n in range(2, 7)]
        assert brief["links"] == [{"title": "PR 1", "url": "https://example.com/pull/1"}]
        assert brief["agent"] == {"claim": None, "agents": [], "open_questions": [], "recent_activity": []}

    @pytest.mark.django_db
    def test_a_detailed_brief_and_a_bad_detail(self, api_key_client, workspace, item):
        brief = api_key_client.get(brief_url(workspace, item, "detailed")).json()
        assert len(brief["comments"]["latest"]) == 7
        assert [child["name"] for child in brief["sub_items"]["items"]] == ["Rotate the bot key"]
        assert api_key_client.get(brief_url(workspace, item, "short")).status_code == status.HTTP_400_BAD_REQUEST

    @pytest.mark.django_db
    def test_a_restricted_guest_gets_no_brief_of_another_users_item(self, workspace, project, item):
        guest = User.objects.create(email="guest@plane.so", username="guest_user")
        WorkspaceMember.objects.create(workspace=workspace, member=guest, role=5)
        ProjectMember.objects.create(project=project, member=guest, role=5, is_active=True)
        client = APIClient()
        client.credentials(HTTP_X_API_KEY=APIToken.objects.create(user=guest, label="guest").token)
        assert client.get(brief_url(workspace, item)).status_code == status.HTTP_404_NOT_FOUND

    @pytest.mark.django_db
    def test_the_mcp_tool_takes_a_key(self, api_token, item):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Bearer " + api_token.token)
        error, brief = tool(client, "workitem_brief", workitem_id=key(item).lower())
        assert not error, brief
        assert brief["name"] == "Rotate tokens" and len(brief["comments"]["latest"]) == 5
