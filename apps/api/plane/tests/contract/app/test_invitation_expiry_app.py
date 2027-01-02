# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""An invitation works for seven days. An expired one joins nobody and says so; an admin sends it again."""

from datetime import timedelta
from unittest.mock import patch

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from plane.authentication.utils.workspace_project_join import process_workspace_project_invitations
from plane.db.models import (
    APIToken,
    Project,
    ProjectMember,
    ProjectMemberInvite,
    WorkspaceMember,
    WorkspaceMemberInvite,
)
from plane.tests.factories import UserFactory

pytestmark = [pytest.mark.contract, pytest.mark.django_db]

EXPIRED = timedelta(days=7, minutes=1)
OPEN = timedelta(days=6, hours=23)
OWN_INVITATIONS = "/api/users/me/workspaces/invitations/"


@pytest.fixture
def invitee(db):
    return UserFactory(email="invitee@plane.so", is_email_verified=True)


@pytest.fixture
def invitee_client(invitee):
    client = APIClient()
    client.force_authenticate(user=invitee)
    return client


def invite(workspace, age, **fields):
    invite = WorkspaceMemberInvite.objects.create(
        workspace=workspace, email="invitee@plane.so", token="first-token", role=15, **fields
    )
    WorkspaceMemberInvite.objects.filter(pk=invite.pk).update(created_at=timezone.now() - age)
    return invite


def join(client, workspace, invite, token):
    return client.post(
        f"/api/workspaces/{workspace.slug}/invitations/{invite.id}/join/",
        {"token": token, "accepted": True},
        format="json",
    )


def is_member(workspace, user):
    return WorkspaceMember.objects.filter(workspace=workspace, member=user, is_active=True).exists()


def test_an_expired_link_says_so_and_joins_nobody(invitee_client, invitee, workspace):
    response = join(invitee_client, workspace, invite(workspace, EXPIRED), "first-token")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data["error_code"] == 4805
    assert not is_member(workspace, invitee)


def test_an_expired_link_says_nothing_without_its_token(invitee_client, workspace):
    response = join(invitee_client, workspace, invite(workspace, EXPIRED), "wrong-token")

    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_an_open_link_joins(invitee_client, invitee, workspace):
    assert join(invitee_client, workspace, invite(workspace, OPEN), "first-token").status_code == status.HTTP_200_OK
    assert is_member(workspace, invitee)


def test_an_expired_one_is_neither_listed_nor_taken_from_the_list(invitee_client, invitee, workspace):
    expired = invite(workspace, EXPIRED)

    assert invitee_client.get(OWN_INVITATIONS).data == []
    response = invitee_client.post(OWN_INVITATIONS, {"invitations": [str(expired.id)]}, format="json")

    assert response.data["error_code"] == 4805
    assert not is_member(workspace, invitee)


@pytest.mark.parametrize("age, joins", [(EXPIRED, False), (OPEN, True)])
def test_signing_in_applies_open_ones_only(invitee, workspace, age, joins):
    invite(workspace, age, accepted=True)
    project = Project.objects.create(name="Invited", identifier="INV", workspace=workspace)
    project_invite = ProjectMemberInvite.objects.create(
        project=project, email=invitee.email, token="project-token", role=15, accepted=True
    )
    ProjectMemberInvite.objects.filter(pk=project_invite.pk).update(created_at=timezone.now() - age)

    process_workspace_project_invitations(user=invitee)

    assert is_member(workspace, invitee) is joins
    assert ProjectMember.objects.filter(project=project, member=invitee).exists() is joins


def test_an_expired_project_invitation_joins_nobody(invitee_client, invitee, workspace):
    project = Project.objects.create(name="Invited", identifier="INV", workspace=workspace)
    invitation = ProjectMemberInvite.objects.create(project=project, email=invitee.email, token="t", role=15)
    ProjectMemberInvite.objects.filter(pk=invitation.pk).update(created_at=timezone.now() - EXPIRED)

    response = invitee_client.post(
        f"/api/workspaces/{workspace.slug}/projects/{project.id}/join/{invitation.id}/",
        {"token": "t", "accepted": True},
        format="json",
    )

    assert response.data["error_code"] == 4805
    assert not ProjectMember.objects.filter(project=project, member=invitee).exists()


def send_in_app(session_client, workspace):
    with patch("plane.app.views.workspace.invite.workspace_invitation.delay"):
        return session_client.post(
            f"/api/workspaces/{workspace.slug}/invitations/",
            {"emails": [{"email": "invitee@plane.so", "role": 5}]},
            format="json",
        )


def send_in_public_api(session_client, workspace):
    token = APIToken.objects.create(user=workspace.owner, label="key", token="plane_api_expiry")
    client = APIClient()
    client.credentials(HTTP_X_API_KEY=token.token)
    return client.post(
        f"/api/v1/workspaces/{workspace.slug}/invitations/", {"email": "invitee@plane.so", "role": 5}, format="json"
    )


@pytest.mark.parametrize("send", [send_in_app, send_in_public_api])
def test_an_admin_sends_an_expired_one_again(session_client, invitee_client, invitee, workspace, send):
    expired = invite(workspace, EXPIRED)

    assert status.is_success(send(session_client, workspace).status_code)

    renewed = WorkspaceMemberInvite.objects.get(workspace=workspace, email=invitee.email)
    assert renewed.id != expired.id
    assert join(invitee_client, workspace, renewed, "first-token").status_code == status.HTTP_403_FORBIDDEN
    assert status.is_success(
        invitee_client.post(OWN_INVITATIONS, {"invitations": [str(renewed.id)]}, format="json").status_code
    )
    assert is_member(workspace, invitee)
