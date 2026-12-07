# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Token scopes (E34): projects, comment-only, no delete and no closing another agent's item, over the public API
and /mcp, carried onto session tokens and narrowed with their key."""

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import AgentInboxMessage, Issue, Project, ProjectMember, State, Workspace
from plane.tests.contract.api.test_mcp import tool
from plane.utils import agent_inbox, agent_sessions, bots
from plane.utils.state_groups import default_states

pytestmark = pytest.mark.contract


@pytest.fixture
def bot(db, workspace, create_user):
    return bots.create_bot(workspace, "Claude", created_by=create_user)


@pytest.fixture
def projects(db, workspace, create_user, bot):
    made = []
    for name, identifier in (("Alpha", "ALP"), ("Beta", "BET")):
        project = Project.objects.create(name=name, identifier=identifier, workspace=workspace, created_by=create_user)
        ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
        State.objects.bulk_create(default_states(project))
        bots.add_to_project(bot, project, 15)
        made.append(project)
    return made


def client_for(token):
    client = APIClient()
    client.credentials(HTTP_X_API_KEY=token.token)
    return client


def items_url(workspace, project, *parts):
    return "/".join([f"/api/v1/workspaces/{workspace.slug}/projects/{project.id}/work-items", *map(str, parts)]) + "/"


@pytest.mark.django_db
def test_a_project_scoped_token_reaches_only_its_projects(workspace, bot, projects):
    alpha, beta = projects
    Issue.objects.create(name="In beta", project=beta)
    client = client_for(bots.issue_token(bot, project_ids=[alpha.id]))

    assert client.get(items_url(workspace, alpha)).status_code == status.HTTP_200_OK
    assert client.get(items_url(workspace, beta)).status_code == status.HTTP_403_FORBIDDEN
    assert client.get(f"/api/v1/workspaces/{workspace.slug}/work-items/BET-1/").status_code == 403
    assert client.get(f"/api/v1/workspaces/{workspace.slug}/work-items/").status_code == 403
    listed = client.get(f"/api/v1/workspaces/{workspace.slug}/projects/").data["results"]
    assert [project["identifier"] for project in listed] == ["ALP"]


@pytest.mark.django_db
def test_the_project_scope_holds_over_mcp(workspace, bot, projects):
    alpha, beta = projects
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION="Bearer " + bots.issue_token(bot, project_ids=[alpha.id]).token)
    error, _ = tool(client, "workitem", action="list", project_id=str(alpha.id))
    assert not error
    error, text = tool(client, "workitem", action="list", project_id=str(beta.id))
    assert error and "does not reach" in text


@pytest.mark.django_db
def test_a_comment_token_comments_and_changes_nothing_else(workspace, bot, projects):
    alpha = projects[0]
    item = Issue.objects.create(name="Read me", project=alpha)
    client = client_for(bots.issue_token(bot, access="comment"))
    url = items_url(workspace, alpha, item.id)

    assert client.get(url).status_code == status.HTTP_200_OK
    response = client.post(url + "comments/", {"comment_html": "<p>Looks right</p>"}, format="json")
    assert response.status_code == status.HTTP_201_CREATED, response.data
    assert client.patch(url, {"name": "Renamed"}, format="json").status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_a_token_without_delete_cannot_delete(workspace, bot, projects):
    alpha = projects[0]
    item = Issue.objects.create(name="Keep me", project=alpha)
    response = client_for(bots.issue_token(bot, can_delete=False)).delete(items_url(workspace, alpha, item.id))
    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert "may not delete" in str(response.data)
    assert Issue.objects.filter(pk=item.pk).exists()


@pytest.mark.django_db
def test_closing_an_item_another_agent_holds_is_refused(workspace, bot, projects, create_user):
    alpha = projects[0]
    other = bots.create_bot(workspace, "Codex", created_by=create_user)
    bots.add_to_project(other, alpha, 15)
    other_session, _, _ = agent_sessions.register(
        bots.issue_token(other), workspace, {"harness": "codex", "external_id": "codex-1"}
    )
    held = Issue.objects.create(name="Held", project=alpha)
    free = Issue.objects.create(name="Free", project=alpha)
    agent_sessions.claim(held, other_session)
    done = State.objects.get(project=alpha, group="completed")
    started = State.objects.filter(project=alpha, group="started").first()
    client = client_for(bots.issue_token(bot, can_close_others=False))

    refused = client.patch(items_url(workspace, alpha, held.id), {"state": str(done.id)}, format="json")
    assert refused.status_code == status.HTTP_403_FORBIDDEN
    moved = client.patch(items_url(workspace, alpha, held.id), {"state": str(started.id)}, format="json")
    assert moved.status_code == status.HTTP_200_OK
    closed = client.patch(items_url(workspace, alpha, free.id), {"state": str(done.id)}, format="json")
    assert closed.status_code == status.HTTP_200_OK


@pytest.mark.django_db
def test_a_session_token_takes_its_keys_scope_and_follows_its_edits(session_client, workspace, bot, projects):
    alpha, beta = projects
    key = bots.issue_token(bot, project_ids=[alpha.id, beta.id])
    _, token, _ = agent_sessions.register(key, workspace, {"harness": "claude-code", "external_id": "claude-1"})
    assert {str(project_id) for project_id in token.project_ids} == {str(alpha.id), str(beta.id)}

    response = session_client.patch(
        f"/api/workspaces/{workspace.slug}/bots/{bot.id}/tokens/{key.id}/",
        {"project_ids": [str(alpha.id)], "can_delete": False},
        format="json",
    )
    assert response.status_code == status.HTTP_200_OK, response.data
    token.refresh_from_db()
    assert ([str(project_id) for project_id in token.project_ids], token.can_delete) == ([str(alpha.id)], False)
    assert client_for(token).get(items_url(workspace, beta)).status_code == status.HTTP_403_FORBIDDEN

    key.refresh_from_db()
    replacement = bots.rotate_token(key)
    assert [str(project_id) for project_id in replacement.project_ids] == [str(alpha.id)]
    token.refresh_from_db()
    assert token.derived_from_id == replacement.id


@pytest.mark.django_db
def test_a_key_names_only_projects_of_its_workspace(session_client, workspace, bot, create_user):
    other = Workspace.objects.create(name="Other", owner=create_user, slug="other-scopes")
    foreign = Project.objects.create(name="Foreign", identifier="FOR", workspace=other, created_by=create_user)
    response = session_client.post(
        f"/api/workspaces/{workspace.slug}/bots/{bot.id}/tokens/",
        {"label": "scoped", "project_ids": [str(foreign.id)]},
        format="json",
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "project_ids" in response.data


@pytest.mark.django_db
def test_a_comment_token_over_mcp_comments_but_does_not_edit(workspace, bot, projects):
    alpha = projects[0]
    item = Issue.objects.create(name="Review me", project=alpha)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION="Bearer " + bots.issue_token(bot, access="comment").token)
    here = {"project_id": str(alpha.id), "workitem_id": str(item.id)}
    error, made = tool(client, "workitem_comment", action="create", comment_html="<p>Checked</p>", **here)
    assert not error, made
    error, text = tool(client, "workitem", action="update", name="Renamed", **here)
    assert error and "only read and comment" in text


@pytest.mark.django_db
def test_without_delete_a_session_still_releases_its_own_claim(workspace, bot, projects):
    alpha = projects[0]
    item = Issue.objects.create(name="Mine for now", project=alpha)
    key = bots.issue_token(bot, can_delete=False)
    _, token, _ = agent_sessions.register(key, workspace, {"harness": "claude-code", "external_id": "claude-2"})
    client = client_for(token)
    url = items_url(workspace, alpha, item.id) + "claim/"
    assert client.post(url, format="json").status_code in (status.HTTP_200_OK, status.HTTP_201_CREATED)
    assert client.delete(url).status_code == status.HTTP_200_OK
    assert client.delete(items_url(workspace, alpha, item.id)).status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_a_project_scoped_token_keeps_its_session_and_reads_members_but_not_dashboards(workspace, bot, projects):
    alpha = projects[0]
    key = bots.issue_token(bot, project_ids=[alpha.id])
    session, token, _ = agent_sessions.register(key, workspace, {"harness": "claude-code", "external_id": "claude-3"})
    client = client_for(token)
    base = f"/api/v1/workspaces/{workspace.slug}"
    assert client.post(f"{base}/agent-sessions/{session.id}/heartbeat/", format="json").status_code == 200
    assert client.get(f"{base}/members/").status_code == status.HTTP_200_OK
    assert client.get(f"{base}/dashboards/").status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_a_scoped_session_neither_reads_nor_acks_another_projects_messages(workspace, bot, projects):
    alpha, beta = projects
    key = bots.issue_token(bot, project_ids=[alpha.id])
    session, token, _ = agent_sessions.register(key, workspace, {"harness": "claude-code", "external_id": "claude-4"})
    for project, dedupe in ((alpha, "here"), (beta, "there")):
        item = Issue.objects.create(name=dedupe, project=project)
        agent_inbox.deliver(
            workspace_id=workspace.id, bot=bot, session=None, kind="mention", dedupe_key=dedupe, issue=item
        )
    client = client_for(token)
    url = f"/api/v1/workspaces/{workspace.slug}/agent-sessions/{session.id}/inbox/"

    read = client.get(url).data
    assert [message["work_item"]["name"] for message in read["results"]] == ["here"]
    assert client.post(url + "ack/", {"through": 10**6}, format="json").data == {"acked": 1}
    assert AgentInboxMessage.objects.get(dedupe_key="there").acked_at is None
