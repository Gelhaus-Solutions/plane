# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The audit log's bot writers (E14, PLANE-148): bots, their projects and their tokens."""

import pytest

from plane.db.models import AuditEvent, Project, ProjectMember

pytestmark = pytest.mark.contract


def events(action):
    return list(AuditEvent.objects.filter(action=action).order_by("created_at"))


@pytest.mark.django_db
def test_a_bot_and_its_tokens_are_recorded(session_client, workspace):
    base = f"/api/workspaces/{workspace.slug}/bots"
    made = session_client.post(f"{base}/", {"name": "Helper", "role": 15}, format="json")
    assert made.status_code == 201, made.data
    bot = str(made.data["id"])

    assert (
        session_client.patch(f"{base}/{bot}/", {"name": "Helper 2", "is_active": False}, format="json").status_code
        == 200
    )
    assert session_client.patch(f"{base}/{bot}/", {"is_active": True}, format="json").status_code == 200
    issued = session_client.post(f"{base}/{bot}/tokens/", {"label": "ci"}, format="json")
    assert issued.status_code == 201, issued.data
    rotated = session_client.post(f"{base}/{bot}/tokens/{issued.data['id']}/rotate/")
    assert rotated.status_code == 201, rotated.data
    assert session_client.delete(f"{base}/{bot}/tokens/{rotated.data['id']}/").status_code == 204
    assert session_client.delete(f"{base}/{bot}/").status_code == 204

    (created,) = events("bot.created")
    assert (created.workspace_id, created.target_id, created.target_label) == (workspace.id, bot, "Helper")
    (updated,) = events("bot.updated")
    assert (updated.before, updated.after) == ({"name": "Helper"}, {"name": "Helper 2"})
    assert len(events("bot.disabled")) == 1 and len(events("bot.enabled")) == 1
    (token_made,) = events("api_token.created")
    assert (token_made.target_id, token_made.target_label) == (str(issued.data["id"]), "ci")
    (token_rotated,) = events("api_token.rotated")
    assert (token_rotated.target_id, token_rotated.before) == (
        str(rotated.data["id"]),
        {"token_id": str(issued.data["id"])},
    )
    (token_revoked,) = events("api_token.revoked")
    assert token_revoked.target_id == str(rotated.data["id"])
    (deleted,) = events("bot.deleted")
    assert deleted.target_id == bot


@pytest.mark.django_db
def test_a_bot_joining_and_leaving_a_project_is_recorded(session_client, workspace, create_user):
    project = Project.objects.create(name="One", identifier="ONE", workspace=workspace)
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    base = f"/api/workspaces/{workspace.slug}/bots"
    bot = str(session_client.post(f"{base}/", {"name": "Helper"}, format="json").data["id"])

    added = session_client.post(f"{base}/{bot}/projects/", {"project_id": str(project.id), "role": 15}, format="json")
    assert added.status_code == 200, added.data
    assert session_client.delete(f"{base}/{bot}/projects/{project.id}/").status_code == 204

    (joined,) = events("bot.project_added")
    assert (joined.target_id, joined.after) == (bot, {"project_id": str(project.id), "role": 15})
    (left,) = events("bot.project_removed")
    assert left.before == {"project_id": str(project.id)}
