# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The bot list names a private project only to its members and to workspace admins."""

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import Project, ProjectMember, WorkspaceMember
from plane.tests.factories import UserFactory
from plane.utils import bots

pytestmark = [pytest.mark.contract, pytest.mark.django_db]

SECRET, PUBLIC = 0, 2


@pytest.fixture
def bot(workspace, create_user):
    bot = bots.create_bot(workspace, "Claude", created_by=create_user)
    for name, network in (("Open", PUBLIC), ("Joined", SECRET), ("Hidden", SECRET)):
        project = Project.objects.create(
            name=name, identifier=name.upper(), network=network, workspace=workspace, created_by=create_user
        )
        ProjectMember.objects.create(project=project, member=bot.user, role=15)
    return bot


@pytest.fixture
def member_client(workspace, bot):
    member = UserFactory()
    WorkspaceMember.objects.create(workspace=workspace, member=member, role=15)
    ProjectMember.objects.create(project=Project.objects.get(name="Joined"), member=member, role=15)
    ProjectMember.objects.create(project=Project.objects.get(name="Hidden"), member=member, role=15, is_active=False)
    client = APIClient()
    client.force_authenticate(user=member)
    return client


def named(client, workspace, bot):
    """The project names in the list and in the bot's own entry."""
    url = f"/api/workspaces/{workspace.slug}/bots/"
    listed, single = client.get(url), client.get(f"{url}{bot.id}/")
    assert (listed.status_code, single.status_code) == (status.HTTP_200_OK, status.HTTP_200_OK)
    return [{project["name"] for project in row["projects"]} for row in (*listed.data, single.data)]


def test_a_member_sees_open_and_joined_projects(member_client, workspace, bot):
    assert named(member_client, workspace, bot) == [{"Open", "Joined"}] * 2


def test_a_workspace_admin_sees_them_all(session_client, workspace, bot):
    assert named(session_client, workspace, bot) == [{"Open", "Joined", "Hidden"}] * 2
