# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Revoking or rotating a bot's key ends the agent sessions opened with it, and only those."""

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import AgentSession, APIToken, Issue, Project, WorkItemClaim
from plane.utils import agent_sessions, bots

pytestmark = [pytest.mark.contract, pytest.mark.django_db]

REFUSED = (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)


@pytest.fixture
def bot(workspace, create_user):
    return bots.create_bot(workspace, "Claude", created_by=create_user)


@pytest.fixture
def key(bot):
    return bots.issue_token(bot, label="first")


def open_session(key, workspace, external_id):
    session, token, _ = agent_sessions.register(key, workspace, {"harness": "other", "external_id": external_id})
    return session, token


def call(workspace, token):
    client = APIClient()
    client.credentials(HTTP_X_API_KEY=token.token)
    return client.get(f"/api/v1/workspaces/{workspace.slug}/agent-sessions/")


def call_mcp(token):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token.token}")
    return client.post("/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, format="json")


def key_url(workspace, bot, key, action=""):
    return f"/api/workspaces/{workspace.slug}/bots/{bot.id}/tokens/{key.id}/{action}"


@pytest.mark.parametrize("verb, action", [("delete", ""), ("post", "rotate/")])
def test_the_sessions_of_the_key_end_and_others_stay(session_client, workspace, bot, key, verb, action):
    other_key = bots.issue_token(bot, label="second")
    session, token = open_session(key, workspace, "opened-with-it")
    _, other = open_session(other_key, workspace, "opened-with-another")
    project = Project.objects.create(name="Keys", identifier="KEY", workspace=workspace)
    agent_sessions.claim(Issue.objects.create(name="Held", project=project, workspace=workspace), session)
    assert call(workspace, token).status_code == status.HTTP_200_OK

    response = getattr(session_client, verb)(key_url(workspace, bot, key, action))
    assert response.status_code in (status.HTTP_204_NO_CONTENT, status.HTTP_201_CREATED)

    refused = call(workspace, token)
    assert refused.status_code in REFUSED
    assert refused.data["detail"] == "This agent session has ended"
    assert call_mcp(token).status_code == status.HTTP_401_UNAUTHORIZED
    session.refresh_from_db()
    assert session.status == AgentSession.Status.ENDED
    assert not WorkItemClaim.objects.filter(session=session, ended_at__isnull=True).exists()
    assert call(workspace, other).status_code == status.HTTP_200_OK
    assert call_mcp(other).status_code == status.HTTP_200_OK


def test_a_session_from_before_the_link_ends_too(session_client, workspace, bot, key):
    session, token = open_session(key, workspace, "older")
    AgentSession.objects.filter(pk=session.pk).update(opened_with=None)

    session_client.delete(key_url(workspace, bot, key))

    assert call(workspace, token).status_code in REFUSED


def test_a_revoked_key_opens_nothing_more(workspace, key):
    APIToken.objects.filter(pk=key.pk).update(is_active=False)

    with pytest.raises(agent_sessions.SessionError):
        open_session(key, workspace, "too-late")


def test_a_session_does_not_outlive_its_key(workspace, bot):
    ends = timezone.now() + timedelta(days=2)
    key = bots.issue_token(bot, label="short", expired_at=ends)

    _, token = open_session(key, workspace, "short-lived")

    assert token.expired_at == ends
