# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""
Invitation updates (``PATCH /api/workspaces/<slug>/invitations/<pk>/``) may only
change ``role``.
"""

import pytest
from rest_framework import status

from plane.db.models import WorkspaceMemberInvite


def _url(slug, pk):
    return f"/api/workspaces/{slug}/invitations/{pk}/"


@pytest.fixture
def invite(workspace):
    return WorkspaceMemberInvite.objects.create(workspace=workspace, email="invitee@plane.so", token="t", role=15)


@pytest.mark.contract
@pytest.mark.django_db
class TestWorkspaceInvitationUpdate:
    def test_admin_can_raise_invite_to_admin(self, session_client, workspace, invite):
        response = session_client.patch(_url(workspace.slug, invite.id), {"role": 20}, format="json")

        assert response.status_code == status.HTTP_200_OK
        invite.refresh_from_db()
        assert invite.role == 20

    @pytest.mark.parametrize("body", [{"accepted": True}, {"role": 5, "accepted": True}, ["role"]])
    def test_fields_other_than_role_are_rejected(self, session_client, workspace, invite, body):
        response = session_client.patch(_url(workspace.slug, invite.id), body, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        invite.refresh_from_db()
        assert invite.role == 15
        assert invite.accepted is False
