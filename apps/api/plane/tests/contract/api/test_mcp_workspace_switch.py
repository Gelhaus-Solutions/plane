# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""/mcp per workspace (E05, PLANE-78): a switched-off workspace is refused; a workspace admin cannot switch it."""

import pytest
from rest_framework.test import APIClient

from plane.db.models import Workspace, WorkspaceMember
from plane.utils import bots

pytestmark = pytest.mark.contract


@pytest.fixture
def bot_client(db, workspace, create_user):
    client = APIClient()
    token = bots.issue_token(bots.create_bot(workspace, "Claude", created_by=create_user))
    client.credentials(HTTP_AUTHORIZATION="Bearer " + token.token)
    return client


def ping(client, slug):
    return client.post(f"/mcp?workspace={slug}", {"jsonrpc": "2.0", "id": 1, "method": "ping"}, format="json")


@pytest.mark.django_db
def test_a_switched_off_workspace_refuses_mcp_and_others_keep_it(bot_client, workspace, create_user):
    other = Workspace.objects.create(name="Other", slug="other", owner=create_user)
    member = WorkspaceMember.objects.get(workspace=workspace, member__is_bot=True)
    WorkspaceMember.objects.create(workspace=other, member=member.member, role=15)
    assert ping(bot_client, workspace.slug).status_code == 200

    Workspace.objects.filter(pk=workspace.pk).update(mcp_enabled=False)
    refused = ping(bot_client, workspace.slug)
    assert refused.status_code == 403
    assert refused.json()["error"]["message"] == f"MCP is turned off for workspace {workspace.slug}"
    batch = bot_client.post(
        f"/mcp?workspace={workspace.slug}",
        [
            {"jsonrpc": "2.0", "id": 7, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 8, "method": "tools/list"},
        ],
        format="json",
    )
    assert batch.status_code == 403
    assert [reply["id"] for reply in batch.json()] == [7, 8]
    assert ping(bot_client, other.slug).status_code == 200

    Workspace.objects.filter(pk=workspace.pk).update(mcp_enabled=True)
    assert ping(bot_client, workspace.slug).status_code == 200


@pytest.mark.django_db
def test_a_workspace_admin_cannot_switch_it_from_the_app(session_client, workspace):
    response = session_client.patch(f"/api/workspaces/{workspace.slug}/", {"mcp_enabled": False}, format="json")
    assert response.status_code == 200, response.data
    assert response.data["mcp_enabled"] is True
    workspace.refresh_from_db()
    assert workspace.mcp_enabled is True
