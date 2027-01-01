# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""
Only workspace admins see an invitation's ``token`` and ``invite_link`` on
``/api/workspaces/<slug>/invitations/``. Members still list pending invitations
(email and role); sending, changing and deleting them is for admins.
"""

import pytest
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import WorkspaceMember, WorkspaceMemberInvite
from plane.tests.factories import UserFactory

ADMIN_INVITE_TOKEN = "admin-invite-token-value"
MEMBER_INVITE_TOKEN = "member-invite-token-value"
TOKEN_FIELDS = {"token", "invite_link"}


def _list_url(slug):
    return f"/api/workspaces/{slug}/invitations/"


def _detail_url(slug, pk):
    return f"/api/workspaces/{slug}/invitations/{pk}/"


def _client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


@pytest.fixture
def member_client(workspace):
    user = UserFactory(username="invitations-member")
    WorkspaceMember.objects.create(workspace=workspace, member=user, role=15, is_active=True)
    return _client(user)


@pytest.fixture
def admin_invite(workspace):
    return WorkspaceMemberInvite.objects.create(
        workspace=workspace, email="new-admin@plane.so", token=ADMIN_INVITE_TOKEN, role=20
    )


@pytest.fixture
def member_invite(workspace):
    return WorkspaceMemberInvite.objects.create(
        workspace=workspace, email="new-member@plane.so", token=MEMBER_INVITE_TOKEN, role=15
    )


def _assert_no_tokens(response):
    body = response.content.decode()
    assert ADMIN_INVITE_TOKEN not in body
    assert MEMBER_INVITE_TOKEN not in body


@pytest.mark.contract
@pytest.mark.django_db
@pytest.mark.usefixtures("admin_invite", "member_invite", "mock_celery")
class TestWorkspaceInvitationTokenVisibility:
    def test_member_list_omits_tokens(self, member_client, workspace):
        response = member_client.get(_list_url(workspace.slug))

        assert response.status_code == status.HTTP_200_OK
        assert {row["email"] for row in response.data} == {"new-admin@plane.so", "new-member@plane.so"}
        for row in response.data:
            assert not TOKEN_FIELDS & set(row)
        _assert_no_tokens(response)

    def test_member_retrieve_omits_token(self, member_client, workspace, admin_invite):
        response = member_client.get(_detail_url(workspace.slug, admin_invite.id))

        assert response.status_code == status.HTTP_200_OK
        assert response.data["role"] == 20
        assert not TOKEN_FIELDS & set(response.data)
        _assert_no_tokens(response)

    def test_member_cannot_join_with_listed_admin_invitation(self, member_client, workspace, admin_invite):
        listed = next(row for row in member_client.get(_list_url(workspace.slug)).data if row["role"] == 20)
        account = UserFactory(email=listed["email"])

        response = _client(account).post(
            reverse("workspace-join", kwargs={"slug": workspace.slug, "pk": listed["id"]}),
            {"accepted": True, "token": listed.get("token", "")},
            format="json",
        )

        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert not WorkspaceMember.objects.filter(workspace=workspace, member=account).exists()
        assert WorkspaceMemberInvite.objects.filter(pk=admin_invite.pk).exists()

    @pytest.mark.parametrize("role", [5, 15])
    def test_only_an_admin_sends_changes_or_deletes(self, workspace, member_invite, role):
        user = UserFactory()
        WorkspaceMember.objects.create(workspace=workspace, member=user, role=role)
        client, detail = _client(user), _detail_url(workspace.slug, member_invite.id)
        before = set(WorkspaceMemberInvite.objects.values_list("email", "role"))

        responses = [
            client.post(_list_url(workspace.slug), {"emails": [{"email": "new@plane.so", "role": 5}]}, format="json"),
            client.patch(detail, {"role": 5}, format="json"),
            client.delete(detail),
        ]

        assert [response.status_code for response in responses] == [status.HTTP_403_FORBIDDEN] * 3
        assert set(WorkspaceMemberInvite.objects.values_list("email", "role")) == before

    def test_admin_list_includes_tokens(self, session_client, workspace):
        response = session_client.get(_list_url(workspace.slug))

        assert response.status_code == status.HTTP_200_OK
        tokens = {row["token"] for row in response.data}
        assert tokens == {ADMIN_INVITE_TOKEN, MEMBER_INVITE_TOKEN}
        for row in response.data:
            assert row["token"] in row["invite_link"]

    def test_admin_can_delete_admin_invitation(self, session_client, workspace, admin_invite):
        response = session_client.delete(_detail_url(workspace.slug, admin_invite.id))

        assert response.status_code == status.HTTP_204_NO_CONTENT

    def test_invitee_joins_with_emailed_token(self, workspace, admin_invite):
        invitee = UserFactory(email=admin_invite.email)

        response = _client(invitee).post(
            reverse("workspace-join", kwargs={"slug": workspace.slug, "pk": admin_invite.id}),
            {"accepted": True, "token": ADMIN_INVITE_TOKEN},
            format="json",
        )

        assert response.status_code == status.HTTP_200_OK
        assert WorkspaceMember.objects.get(workspace=workspace, member=invitee).role == 20
