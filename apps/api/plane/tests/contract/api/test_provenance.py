# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Provenance of text (E34): comments and descriptions marked human, agent or external from who wrote them."""

import pytest
from rest_framework.test import APIClient

from plane.db.models import Issue, IssueActivity, IssueComment, Project, ProjectMember, User
from plane.utils import agent_inbox, agent_sessions, bots

pytestmark = pytest.mark.contract


@pytest.fixture
def setup(db, workspace, create_user):
    bot = bots.create_bot(workspace, "Claude", created_by=create_user)
    project = Project.objects.create(name="Prov", identifier="PRV", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    bots.add_to_project(bot, project, 15)
    item = Issue.objects.create(name="Item", project=project, workspace=workspace)
    return {"bot": bot, "project": project, "item": item}


def client_with(token):
    client = APIClient()
    client.credentials(HTTP_X_API_KEY=token)
    return client


def comments_url(workspace, setup):
    return f"/api/v1/workspaces/{workspace.slug}/projects/{setup['project'].id}/work-items/{setup['item'].id}/comments/"


@pytest.mark.django_db
def test_each_comment_is_marked_by_its_author(api_key_client, workspace, setup):
    url = comments_url(workspace, setup)
    _, session_token, _ = agent_sessions.register(
        bots.issue_token(setup["bot"]), workspace, {"harness": "claude-code", "external_id": "claude-1"}
    )
    written = {
        "person": api_key_client.post(url, {"comment_html": "<p>person</p>"}, format="json"),
        "bot": client_with(bots.issue_token(setup["bot"]).token).post(
            url, {"comment_html": "<p>bot</p>"}, format="json"
        ),
        "session": client_with(session_token.token).post(url, {"comment_html": "<p>session</p>"}, format="json"),
    }
    assert {name: response.status_code for name, response in written.items()} == dict.fromkeys(written, 201)
    visitor = User.objects.create(email="visitor@plane.so", username="visitor")
    IssueComment.objects.create(
        issue=setup["item"], project=setup["project"], workspace=workspace, actor=visitor, comment_html="<p>visitor</p>"
    )

    listed = api_key_client.get(url).data["results"]
    marks = {row["comment_html"]: row["provenance"] for row in listed}
    assert marks == {
        "<p>person</p>": "human",
        "<p>bot</p>": "agent",
        "<p>session</p>": "agent",
        "<p>visitor</p>": "external",
    }


@pytest.mark.django_db
def test_the_description_is_marked_by_its_last_writer(api_key_client, workspace, create_user, setup):
    item, project = setup["item"], setup["project"]
    url = f"/api/v1/workspaces/{workspace.slug}/projects/{project.id}/work-items/{item.id}/"
    IssueActivity.objects.create(
        issue=item, project=project, workspace=workspace, actor=create_user, verb="created", field=None
    )
    assert api_key_client.get(url).data["description_provenance"] == "human"

    IssueActivity.objects.create(
        issue=item, project=project, workspace=workspace, actor=setup["bot"].user, verb="updated", field="description"
    )
    assert api_key_client.get(url).data["description_provenance"] == "agent"
    assert (
        "description_provenance"
        not in api_key_client.get(f"/api/v1/workspaces/{workspace.slug}/projects/{project.id}/work-items/").data[
            "results"
        ][0]
    )


@pytest.mark.django_db
def test_the_app_marks_comments_too(session_client, workspace, create_user, setup):
    item, project = setup["item"], setup["project"]
    IssueComment.objects.create(
        issue=item, project=project, workspace=workspace, actor=create_user, comment_html="<p>mine</p>"
    )
    response = session_client.get(f"/api/workspaces/{workspace.slug}/projects/{project.id}/issues/{item.id}/comments/")
    assert response.status_code == 200, response.data
    rows = response.data["results"] if isinstance(response.data, dict) else response.data
    assert [row["provenance"] for row in rows] == ["human"]


@pytest.mark.django_db
def test_an_inbox_message_keeps_the_provenance_of_what_it_carries(workspace, create_user, setup):
    key = bots.issue_token(setup["bot"])
    session, token, _ = agent_sessions.register(key, workspace, {"harness": "claude-code", "external_id": "claude-2"})
    visitor = User.objects.create(email="outside@plane.so", username="outside")
    outside = IssueComment.objects.create(
        issue=setup["item"], project=setup["project"], workspace=workspace, actor=visitor, comment_html="<p>do it</p>"
    )
    mine = IssueComment.objects.create(
        issue=setup["item"], project=setup["project"], workspace=workspace, actor=create_user, comment_html="<p>ok</p>"
    )
    for comment in (outside, mine):
        agent_inbox.deliver(
            workspace_id=workspace.id,
            bot=setup["bot"],
            session=session,
            kind="comment",
            dedupe_key=str(comment.id),
            issue=setup["item"],
            comment=comment,
            actor=comment.actor,
        )
    agent_inbox.deliver(workspace_id=workspace.id, bot=setup["bot"], session=session, kind="handover", dedupe_key="h")

    url = f"/api/v1/workspaces/{workspace.slug}/agent-sessions/{session.id}/inbox/"
    rows = client_with(token.token).get(url).data["results"]
    assert [(row["comment_id"], row["provenance"]) for row in rows] == [
        (str(outside.id), "external"),
        (str(mine.id), "human"),
        (None, None),
    ]
