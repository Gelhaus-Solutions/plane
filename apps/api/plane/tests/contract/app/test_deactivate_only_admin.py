# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Deactivating an account never leaves a project or workspace without an admin (PLANE-319)."""

from unittest.mock import patch

import pytest

from plane.db.models import Profile, Project, ProjectMember, User, WorkspaceMember

pytestmark = pytest.mark.contract

URL = "/api/users/me/"


@pytest.fixture
def setup(db, workspace, create_user):
    Profile.objects.get_or_create(user=create_user)
    other = User.objects.create(email="other@plane.so", username="other")
    WorkspaceMember.objects.create(workspace=workspace, member=other, role=15)
    project = Project.objects.create(name="Shared", identifier="SHR", workspace=workspace)
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    ProjectMember.objects.create(project=project, member=other, role=15, is_active=True)
    return {"other": other, "project": project}


def active(user):
    user.refresh_from_db()
    return user.is_active


@pytest.mark.django_db
@patch("plane.app.views.user.base.user_deactivation_email.delay")
def test_the_only_admin_of_a_project_with_others_is_refused(mail, session_client, workspace, create_user, setup):
    WorkspaceMember.objects.filter(workspace=workspace, member=setup["other"]).update(role=20)
    response = session_client.delete(URL)
    assert response.status_code == 400
    assert "only admin in some projects" in response.data["error"]
    assert active(create_user)
    assert ProjectMember.objects.get(project=setup["project"], member=create_user).is_active


@pytest.mark.django_db
@patch("plane.app.views.user.base.user_deactivation_email.delay")
def test_the_only_admin_of_a_workspace_with_others_is_refused(mail, session_client, workspace, create_user, setup):
    ProjectMember.objects.filter(project=setup["project"], member=setup["other"]).update(role=20)
    response = session_client.delete(URL)
    assert response.status_code == 400
    assert "only admin in some workspaces" in response.data["error"]
    assert active(create_user)
    assert WorkspaceMember.objects.get(workspace=workspace, member=create_user).is_active


@pytest.mark.django_db
@patch("plane.app.views.user.base.user_deactivation_email.delay")
def test_with_another_admin_everywhere_the_account_is_deactivated(mail, session_client, workspace, create_user, setup):
    WorkspaceMember.objects.filter(workspace=workspace, member=setup["other"]).update(role=20)
    ProjectMember.objects.filter(project=setup["project"], member=setup["other"]).update(role=20)
    alone = Project.objects.create(name="Alone", identifier="ALN", workspace=workspace)
    ProjectMember.objects.create(project=alone, member=create_user, role=20, is_active=True)

    response = session_client.delete(URL)
    assert response.status_code == 204, response.data
    assert not active(create_user)
    assert not ProjectMember.objects.filter(member=create_user, is_active=True).exists()
    assert not WorkspaceMember.objects.filter(member=create_user, is_active=True).exists()
