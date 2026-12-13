# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""A restricted guest sees agents, claims, questions and agent activity only on the work items it created, on the
public API and in the web app alike."""

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import APIToken, Issue, Project, ProjectMember, User, WorkItemClaim, WorkspaceMember
from plane.utils import agent_assignments, agent_sessions, agent_steering, bots

pytestmark = pytest.mark.contract


@pytest.fixture
def bot(db, workspace, create_user):
    return bots.create_bot(workspace, "Claude", created_by=create_user)


@pytest.fixture
def guest(db, workspace):
    user = User.objects.create(email="guest@plane.so", username="guest_user")
    WorkspaceMember.objects.create(workspace=workspace, member=user, role=5)
    return user


@pytest.fixture
def project(db, workspace, create_user, bot, guest):
    project = Project.objects.create(name="Gate", identifier="GTE", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    ProjectMember.objects.create(project=project, member=guest, role=5, is_active=True)
    bots.add_to_project(bot, project, 15)
    return project


def made_by(project, user, name):
    issue = Issue(name=name, project=project)
    # BaseModel.save() takes the creator from the request context unless it is passed
    issue.save(created_by_id=user.id)
    return issue


@pytest.fixture
def items(project, create_user, guest, bot, workspace):
    theirs = made_by(project, create_user, "Rotate tokens")
    mine = made_by(project, guest, "Guest's own")
    key = bots.issue_token(bot, label="claude")
    session, _, _ = agent_sessions.register(key, workspace, {"harness": "claude-code", "external_id": "gate-1"})
    for issue in (theirs, mine):
        agent_assignments.assign(issue, bot, session=session)
        agent_sessions.claim(issue, session)
        agent_steering.ask(issue, session, f"Which way for {issue.name}?")
    return theirs, mine


@pytest.fixture
def guest_api(guest):
    client = APIClient()
    client.credentials(HTTP_X_API_KEY=APIToken.objects.create(user=guest, label="guest").token)
    return client


@pytest.fixture
def guest_app(guest):
    client = APIClient()
    client.force_authenticate(user=guest)
    return client


def api_url(workspace, issue, tail):
    return f"/api/v1/workspaces/{workspace.slug}/projects/{issue.project_id}/work-items/{issue.id}/{tail}"


def app_url(workspace, issue, tail):
    return f"/api/workspaces/{workspace.slug}/projects/{issue.project_id}/issues/{issue.id}/{tail}"


class TestRestrictedGuest:
    @pytest.mark.django_db
    def test_the_public_api_hides_another_users_item(self, workspace, items, guest_api):
        theirs, mine = items
        for tail in ("claim/", "agents/", "agent-activity/", "questions/", "properties/"):
            assert guest_api.get(api_url(workspace, theirs, tail)).status_code == status.HTTP_404_NOT_FOUND, tail
            assert guest_api.get(api_url(workspace, mine, tail)).status_code == status.HTTP_200_OK, tail

    @pytest.mark.django_db
    def test_the_app_hides_another_users_item(self, workspace, items, guest_app):
        theirs, mine = items
        for tail in ("agents/", "agent-activity/"):
            assert guest_app.get(app_url(workspace, theirs, tail)).status_code == status.HTTP_404_NOT_FOUND, tail
            assert guest_app.get(app_url(workspace, mine, tail)).status_code == status.HTTP_200_OK, tail

    @pytest.mark.django_db
    def test_agent_rows_list_only_the_guests_own_items(self, workspace, project, items, guest_app, session_client):
        theirs, mine = items
        rows_url = f"/api/workspaces/{workspace.slug}/projects/{project.id}/agent-rows/"
        response = guest_app.get(rows_url)
        assert response.status_code == status.HTTP_200_OK, response.content
        assert [row["issue_id"] for row in response.json()["results"]] == [str(mine.id)]
        everyone = {row["issue_id"] for row in session_client.get(rows_url).json()["results"]}
        assert everyone == {str(theirs.id), str(mine.id)}

    @pytest.mark.django_db
    def test_needs_you_and_the_session_card_leave_out_a_project_it_is_a_guest_in(
        self, workspace, items, guest, guest_app
    ):
        WorkspaceMember.objects.filter(workspace=workspace, member=guest).update(role=15)
        theirs, _ = items
        needs = guest_app.get(f"/api/workspaces/{workspace.slug}/needs-you/")
        assert needs.status_code == status.HTTP_200_OK, needs.content
        assert needs.json()["questions"] == []
        session_id = WorkItemClaim.objects.get(issue=theirs, ended_at__isnull=True).session_id
        card = guest_app.get(f"/api/workspaces/{workspace.slug}/agent-sessions/{session_id}/")
        assert card.status_code == status.HTTP_200_OK and card.json()["holds"] == []

    @pytest.mark.django_db
    def test_a_guest_who_may_see_everything_sees_everything(self, workspace, project, items, guest_api):
        Project.objects.filter(pk=project.pk).update(guest_view_all_features=True)
        theirs, _ = items
        assert guest_api.get(api_url(workspace, theirs, "questions/")).status_code == status.HTTP_200_OK
