# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The audit log's writers for what an admin does to people, invitations, webhooks, projects, public boards, exports
and work items, in the app, in God mode and through the public API."""

import uuid
from unittest.mock import patch

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from plane.authentication.views.app.password_management import generate_password_token
from plane.db.models import (
    AuditEvent,
    Issue,
    Project,
    ProjectMember,
    ProjectMemberInvite,
    User,
    Webhook,
    WorkspaceMember,
    WorkspaceMemberInvite,
)
from plane.license.models import Instance, InstanceAdmin

pytestmark = [pytest.mark.contract, pytest.mark.django_db]

PASSWORD = "Tr0ub4dor&3-horse"
SECRET_PATH = "T000/B000/secret-part"


@pytest.fixture(autouse=True)
def quiet(monkeypatch, mock_celery):
    for task in (
        "plane.app.views.workspace.invite.workspace_invitation",
        "plane.app.views.project.base.webhook_activity",
        "plane.api.views.project.webhook_activity",
        "plane.app.views.exporter.base.issue_export_task",
        "plane.license.api.views.user_actions.forgot_password",
    ):
        monkeypatch.setattr(f"{task}.delay", lambda *args, **kwargs: None)


@pytest.fixture
def person(workspace):
    user = User.objects.create(email="person@plane.so", username="person", display_name="person")
    WorkspaceMember.objects.create(workspace=workspace, member=user, role=15)
    return user


@pytest.fixture
def project(workspace, create_user):
    project = Project.objects.create(name="One", identifier="ONE", network=0, workspace=workspace)
    ProjectMember.objects.create(project=project, member=create_user, role=20)
    return project


@pytest.fixture(params=["/api", "/api/v1"])
def both(request, session_client, api_token):
    """The app and the public API: the client and the start of its paths."""
    if request.param == "/api/v1":
        session_client.force_authenticate(user=None)
        session_client.credentials(HTTP_X_API_KEY=api_token.token)
    return session_client, request.param


def one(action):
    (event,) = AuditEvent.objects.filter(action=action)
    return event


def ok(response):
    assert response.status_code < 400, getattr(response, "data", response)
    return response


def test_god_mode_actions_on_a_person(session_client, create_user, person, monkeypatch):
    monkeypatch.setenv("EMAIL_HOST", "mail.example.test")
    instance = Instance.objects.create(
        instance_id=str(uuid.uuid4()), current_version="1", last_checked_at=timezone.now(), is_setup_done=True
    )
    InstanceAdmin.objects.create(instance=instance, user=create_user, role=20)
    url = f"/api/instances/users/{person.id}"

    ok(session_client.patch(f"{url}/profile/", {"first_name": "Ada", "display_name": "person"}, format="json"))
    for action in ("sign-out", "password-reset", "deactivate", "reactivate"):
        ok(session_client.post(f"{url}/{action}/"))

    updated = one("user.updated")
    assert (updated.before, updated.after) == ({"first_name": ""}, {"first_name": "Ada"})
    assert one("user.signed_out").after == {"sessions": 0}
    for action in ("user.updated", "user.signed_out", "user.password_reset_sent", "user.deactivated"):
        assert (one(action).actor_id, one(action).target_id) == (create_user.id, str(person.id))
    assert one("user.reactivated").target_label == person.email


def test_choosing_a_password_and_resetting_it(session_client, create_user, user_data):
    with patch("plane.authentication.views.common.user_login"):
        ok(
            session_client.post(
                "/auth/change-password/",
                {"old_password": user_data["password"], "new_password": PASSWORD},
                format="json",
            )
        )
    create_user.refresh_from_db()
    uidb64, token = generate_password_token(user=create_user)
    Client().post(reverse("forgot-password", kwargs={"uidb64": uidb64, "token": token}), {"password": PASSWORD + "2"})

    events = AuditEvent.objects.filter(action="user.password_changed").order_by("created_at")
    assert [event.after for event in events] == [{"via": "settings"}, {"via": "reset_link"}]
    assert {event.actor_id for event in events} == {create_user.id}


def test_workspace_invitations(both, workspace, create_user):
    client, api = both
    url = f"{api}/workspaces/{workspace.slug}/invitations/"
    invitation = {"email": "new@plane.so", "role": 15}
    ok(client.post(url, invitation if api.endswith("v1") else {"emails": [invitation]}, format="json"))
    invite = WorkspaceMemberInvite.objects.get(email="new@plane.so")
    ok(client.patch(f"{url}{invite.id}/", {"role": 20}, format="json"))
    ok(client.delete(f"{url}{invite.id}/"))

    sent, changed, deleted = (one(f"workspace_invitation.{name}") for name in ("sent", "role_changed", "deleted"))
    assert (sent.target_id, sent.target_label, sent.after) == (str(invite.id), "new@plane.so", {"role": 15})
    assert (changed.before, changed.after) == ({"role": 15}, {"role": 20})
    assert deleted.before == {"role": 20}
    assert {event.actor_id for event in (sent, changed, deleted)} == {create_user.id}
    assert {event.workspace_id for event in (sent, changed, deleted)} == {workspace.id}


def test_an_address_invited_already_is_not_recorded_again(session_client, workspace):
    WorkspaceMemberInvite.objects.create(workspace=workspace, email="new@plane.so", token="t", role=5)

    ok(
        session_client.post(
            f"/api/workspaces/{workspace.slug}/invitations/",
            {"emails": [{"email": "new@plane.so", "role": 20}]},
            format="json",
        )
    )

    assert not AuditEvent.objects.filter(action="workspace_invitation.sent").exists()


def test_deleting_a_project_invitation(session_client, workspace, project):
    invite = ProjectMemberInvite.objects.create(project=project, email="new@plane.so", token="t", role=15)

    ok(session_client.delete(f"/api/workspaces/{workspace.slug}/projects/{project.id}/invitations/{invite.id}/"))

    assert not ProjectMemberInvite.objects.filter(pk=invite.pk).exists()
    event = one("project_invitation.deleted")
    assert (event.target_label, event.before) == ("new@plane.so", {"role": 15, "project_id": str(project.id)})


def test_webhooks_without_their_url_or_secret(session_client, workspace):
    url = f"/api/workspaces/{workspace.slug}/webhooks/"
    with patch("plane.app.serializers.webhook.validate_url"):
        ok(session_client.post(url, {"url": f"https://hooks.example.com/{SECRET_PATH}", "issue": True}, format="json"))
        webhook = Webhook.objects.get(workspace=workspace)
        secrets = [webhook.secret_key]
        ok(session_client.patch(f"{url}{webhook.id}/", {"url": f"https://other.example.com/{SECRET_PATH}"}, "json"))
    ok(session_client.post(f"{url}{webhook.id}/regenerate/"))
    webhook.refresh_from_db()
    secrets.append(webhook.secret_key)
    ok(session_client.delete(f"{url}{webhook.id}/"))

    values = {"host": "hooks.example.com", "is_active": True, "events": ["issue"]}
    assert one("webhook.created").after == values
    assert one("webhook.updated").before == {"host": "hooks.example.com", "url_changed": False}
    assert one("webhook.updated").after == {"host": "other.example.com", "url_changed": True}
    assert one("webhook.secret_renewed").target_id == str(webhook.id)
    assert one("webhook.deleted").before == {**values, "host": "other.example.com"}
    kept = str(list(AuditEvent.objects.values_list("before", "after", "target_label")))
    assert not [secret for secret in (SECRET_PATH, *secrets) if secret in kept]


def test_projects_from_creation_to_deletion(both, workspace, create_user):
    client, api = both
    url = f"{api}/workspaces/{workspace.slug}/projects/"
    ok(client.post(url, {"name": "Two", "identifier": "TWO", "network": 0}, format="json"))
    project = Project.objects.get(identifier="TWO")
    detail = f"{url}{project.id}/"
    ok(client.patch(detail, {"network": 2, "guest_view_all_features": True, "description": "x"}, format="json"))
    ok(client.patch(detail, {"description": "y"}, format="json"))
    ok(client.post(f"{detail}archive/"))
    ok(client.delete(f"{detail}archive/"))
    ok(client.delete(detail))

    created, updated, *rest = (
        one(f"project.{name}") for name in ("created", "updated", "archived", "restored", "deleted")
    )
    assert (created.after["name"], created.after["network"]) == ("Two", 2 if api.endswith("v1") else 0)
    # The public API does not take the network
    opened = ({}, {}) if api.endswith("v1") else ({"network": 0}, {"network": 2})
    assert updated.before == {**opened[0], "guest_view_all_features": False}
    assert updated.after == {**opened[1], "guest_view_all_features": True}
    for event in (created, updated, *rest):
        assert (event.workspace_id, event.target_id, event.actor_id) == (workspace.id, str(project.id), create_user.id)
        assert event.target_label == "TWO Two"


def test_project_members_through_the_public_api(api_key_client, workspace, project, person):
    url = f"/api/v1/workspaces/{workspace.slug}/projects/{project.id}/members/"
    ok(api_key_client.post(url, {"member": str(person.id), "role": 5}, format="json"))
    member = ProjectMember.objects.get(project=project, member=person)
    ok(api_key_client.patch(f"{url}{member.id}/", {"role": 15}, format="json"))
    ok(api_key_client.delete(f"{url}{member.id}/"))

    assert (one("project_member.added").target_label, one("project_member.added").after) == (person.email, {"role": 5})
    changed = one("project_member.role_changed")
    assert (changed.before, changed.after) == ({"role": 5}, {"role": 15})
    assert one("project_member.removed").before == {"role": 15}


def test_public_boards(session_client, workspace, project):
    url = f"/api/workspaces/{workspace.slug}/projects/{project.id}/project-deploy-boards/"
    board = ok(session_client.post(url, {"is_votes_enabled": True}, format="json")).data
    ok(session_client.patch(f"{url}{board['id']}/", {"is_comments_enabled": True}, format="json"))
    ok(session_client.delete(f"{url}{board['id']}/"))

    assert one("project.published").after["is_votes_enabled"] is True
    updated = one("project.publication_updated")
    assert (updated.before, updated.after) == ({"is_comments_enabled": False}, {"is_comments_enabled": True})
    assert one("project.unpublished").target_id == str(project.id)


def test_an_export(session_client, workspace, project, create_user):
    ok(session_client.post(f"/api/workspaces/{workspace.slug}/export-issues/", {"provider": "csv"}, format="json"))

    event = one("work_items.exported")
    assert (event.actor_id, event.after) == (create_user.id, {"provider": "csv", "projects": [str(project.id)]})


def test_deleting_a_work_item(both, workspace, project):
    client, api = both
    issue = Issue.objects.create(name="Gone", project=project, workspace=workspace)
    path = "work-items" if api.endswith("v1") else "issues"

    ok(client.delete(f"{api}/workspaces/{workspace.slug}/projects/{project.id}/{path}/{issue.id}/"))

    event = one("work_item.deleted")
    assert (event.target_id, event.target_label) == (str(issue.id), f"ONE-{issue.sequence_id} Gone")


def test_deleting_several_work_items(session_client, workspace, project):
    issues = [Issue.objects.create(name=name, project=project, workspace=workspace) for name in ("A", "B")]

    ok(
        session_client.delete(
            f"/api/workspaces/{workspace.slug}/projects/{project.id}/bulk-delete-issues/",
            {"issue_ids": [str(issue.id) for issue in issues]},
            format="json",
        )
    )

    deleted = AuditEvent.objects.filter(action="work_item.deleted").values_list("target_id", flat=True)
    assert set(deleted) == {str(issue.id) for issue in issues}
