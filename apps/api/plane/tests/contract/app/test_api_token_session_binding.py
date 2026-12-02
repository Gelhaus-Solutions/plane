# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""A personal API token cannot be tied to an agent session by editing it, so it cannot read that session's inbox."""

import pytest
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import APIToken, User, WorkspaceMember
from plane.utils import agent_sessions, bots

pytestmark = pytest.mark.contract


@pytest.mark.django_db
def test_patch_leaves_the_agent_session_alone(workspace, create_user):
    bot = bots.create_bot(workspace, "Claude", created_by=create_user)
    session, _, _ = agent_sessions.register(
        bots.issue_token(bot), workspace, {"harness": "claude-code", "external_id": "claude-1"}
    )
    member = User.objects.create(email="member@plane.so", username="member")
    WorkspaceMember.objects.create(workspace=workspace, member=member, role=15)
    personal = APIToken.objects.create(user=member, label="mine")
    app = APIClient()
    app.force_authenticate(user=member)

    response = app.patch(
        reverse("api-tokens-details", kwargs={"pk": personal.pk}),
        {"agent_session": str(session.id), "label": "renamed"},
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK, response.data
    personal.refresh_from_db()
    assert (personal.label, personal.agent_session_id) == ("renamed", None)
    client = APIClient()
    client.credentials(HTTP_X_API_KEY=personal.token)
    inbox = client.get(f"/api/v1/workspaces/{workspace.slug}/agent-sessions/{session.id}/inbox/")
    assert inbox.status_code == status.HTTP_403_FORBIDDEN
