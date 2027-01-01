# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The audit log (E14): events are written once and never changed, and the first writers record who did what."""

import uuid
from datetime import timedelta

import pytest
from django.contrib.sessions.middleware import SessionMiddleware
from django.db import connection
from django.test import RequestFactory
from django.utils import timezone
from rest_framework import status
from opentelemetry.sdk._logs import LoggerProvider
from opentelemetry.sdk._logs.export import InMemoryLogRecordExporter, SimpleLogRecordProcessor
from rest_framework.test import APIClient

from plane.authentication.adapter.error import AuthenticationException
from plane.authentication.utils.login import user_login
from plane.bgtasks.cleanup_task import prune_audit_events
from plane.db.models import (
    AUDIT_RETENTION_DAYS,
    APIToken,
    AuditEvent,
    AuditEventImmutable,
    Project,
    ProjectMember,
    User,
    Workspace,
    WorkspaceMember,
)
from plane.license.models import Instance, InstanceAdmin, InstanceConfiguration
from plane.utils import agent_sessions, bots
from plane.utils.agent_session_context import acting_as
from plane.utils import audit_export
from plane.utils.audit import _ip, record

pytestmark = pytest.mark.contract


@pytest.fixture
def admin_client(db, create_user):
    instance = Instance.objects.create(
        instance_name="Test",
        instance_id=str(uuid.uuid4()),
        current_version="1.0.0",
        domain="http://localhost:8000",
        last_checked_at=timezone.now(),
        is_setup_done=True,
    )
    InstanceAdmin.objects.create(instance=instance, user=create_user, role=20)
    client = APIClient(REMOTE_ADDR="203.0.113.7", HTTP_USER_AGENT="audit-spec")
    client.force_authenticate(user=create_user)
    return client


@pytest.mark.django_db
def test_an_event_is_never_changed():
    event = record("spec.happened", target_label="once")
    with pytest.raises(AuditEventImmutable):
        event.save()
    with pytest.raises(AuditEventImmutable):
        event.delete()
    with pytest.raises(AuditEventImmutable):
        AuditEvent.objects.filter(pk=event.pk).update(action="changed")
    with pytest.raises(AuditEventImmutable):
        AuditEvent.objects.filter(pk=event.pk).delete()
    assert AuditEvent.objects.get(pk=event.pk).actor_kind == AuditEvent.ActorKind.SYSTEM


@pytest.mark.django_db
def test_a_personal_token_is_recorded_when_made_and_revoked(admin_client, create_user):
    made = admin_client.post("/api/users/api-tokens/", {"label": "laptop"}, format="json")
    assert made.status_code == status.HTTP_201_CREATED, made.data
    token = APIToken.objects.get(pk=made.data["id"])
    assert admin_client.delete(f"/api/users/api-tokens/{token.id}/").status_code == status.HTTP_204_NO_CONTENT

    events = list(AuditEvent.objects.filter(target_id=str(token.id)).order_by("created_at"))
    assert [event.action for event in events] == ["api_token.created", "api_token.revoked"]
    first = events[0]
    assert (first.actor_id, first.actor_kind, first.actor_label) == (create_user.id, "human", create_user.email)
    assert (first.ip, first.user_agent, first.target_label) == ("203.0.113.7", "audit-spec", "laptop")
    assert token.token not in str([(event.before, event.after) for event in events])


@pytest.mark.django_db
def test_god_mode_switching_a_bot_off_is_recorded(admin_client, workspace, create_user):
    bot = bots.create_bot(workspace, "Codex", created_by=create_user)
    response = admin_client.patch(f"/api/instances/bots/{bot.id}/", {"is_active": False}, format="json")
    assert response.status_code == status.HTTP_200_OK, response.data
    event = AuditEvent.objects.get(action="bot.disabled")
    assert (event.workspace_id, event.target_id) == (workspace.id, str(bot.id))
    assert (event.before, event.after) == ({"is_active": True}, {"is_active": False})


@pytest.mark.django_db
def test_instance_settings_record_which_keys_changed_but_no_values(admin_client):
    InstanceConfiguration.objects.create(key="EMAIL_HOST", value="", category="SMTP")
    InstanceConfiguration.objects.create(key="EMAIL_HOST_PASSWORD", value="", category="SMTP", is_encrypted=True)
    response = admin_client.patch(
        "/api/instances/configurations/",
        {"EMAIL_HOST": "smtp.example.test", "EMAIL_HOST_PASSWORD": "not-a-real-one"},
        format="json",
    )
    assert response.status_code == status.HTTP_200_OK, response.data
    event = AuditEvent.objects.get(action="instance.settings_changed")
    assert event.after == {"keys": ["EMAIL_HOST", "EMAIL_HOST_PASSWORD"]}
    assert "not-a-real-one" not in str(event.after) and event.before is None


@pytest.mark.django_db
def test_an_event_names_the_agent_session(workspace, create_user):
    bot = bots.create_bot(workspace, "Claude", created_by=create_user)
    session, _, _ = agent_sessions.register(
        bots.issue_token(bot), workspace, {"harness": "claude-code", "external_id": "claude-1"}
    )
    with acting_as(session.id):
        event = record("spec.by_agent", actor=bot.user, workspace_id=workspace.id)
    assert (event.actor_kind, event.agent_session_id, event.workspace_id) == ("bot", session.id, workspace.id)


def test_only_the_address_the_proxy_saw_is_recorded():
    factory = RequestFactory(REMOTE_ADDR="10.0.0.1")
    # what a client writes into the header itself stands on the left
    assert _ip(factory.get("/", HTTP_X_FORWARDED_FOR="203.0.113.9, 198.51.100.4")) == "198.51.100.4"
    assert _ip(factory.get("/", HTTP_X_FORWARDED_FOR="198.51.100.4, <script>")) == "10.0.0.1"
    assert _ip(factory.get("/", REMOTE_ADDR="unix:")) is None


@pytest.mark.django_db
def test_events_past_the_retention_are_pruned():
    old, recent = record("spec.old"), record("spec.recent")
    with connection.cursor() as cursor:
        # the spec database is built without migrations, so it has no trigger to stop this
        cursor.execute(
            "UPDATE audit_events SET created_at = %s WHERE id = %s",
            [timezone.now() - timedelta(days=AUDIT_RETENTION_DAYS + 1), old.id],
        )
    assert prune_audit_events() == 1
    assert list(AuditEvent.objects.values_list("id", flat=True)) == [recent.id]


@pytest.mark.django_db
def test_god_mode_reads_the_log_filtered_and_as_csv(admin_client, workspace):
    record("api_token.created", workspace_id=workspace.id, target_label="=HYPERLINK(1)")
    record("api_token.revoked", workspace_id=workspace.id)
    record("bot.disabled")

    listed = admin_client.get("/api/instances/audit-events/", {"action": "api_token.*"})
    assert listed.status_code == status.HTTP_200_OK, listed.data
    assert sorted(row["action"] for row in listed.data["results"]) == ["api_token.created", "api_token.revoked"]
    assert admin_client.get("/api/instances/audit-events/", {"since": "soon"}).status_code == 400

    exported = admin_client.get("/api/instances/audit-events/", {"action": "api_token.created", "export": "csv"})
    assert exported["Content-Type"].startswith("text/csv")
    lines = exported.content.decode().splitlines()
    assert lines[0].startswith("created_at,action,")
    assert "'=HYPERLINK(1)" in lines[1]


@pytest.mark.django_db
def test_a_workspace_admin_reads_only_their_workspace(session_client, workspace, create_user):
    other = Workspace.objects.create(name="Other", owner=create_user, slug="other-audit")
    record("here.happened", workspace_id=workspace.id)
    record("there.happened", workspace_id=other.id)

    response = session_client.get(f"/api/workspaces/{workspace.slug}/audit-events/", {"workspace_id": str(other.id)})
    assert response.status_code == status.HTTP_200_OK, response.data
    assert [row["action"] for row in response.data["results"]] == ["here.happened"]

    member = User.objects.create(email="member@plane.so", username="member")
    WorkspaceMember.objects.create(workspace=workspace, member=member, role=15)
    client = APIClient()
    client.force_authenticate(user=member)
    assert client.get(f"/api/workspaces/{workspace.slug}/audit-events/").status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_an_event_goes_to_the_collector_when_one_is_set(monkeypatch):
    provider, memory = LoggerProvider(), InMemoryLogRecordExporter()
    provider.add_log_record_processor(SimpleLogRecordProcessor(memory))
    monkeypatch.setattr(audit_export, "_audit_logger", lambda: provider.get_logger("spec"))

    record("spec.exported", target_label="Runbook", after={"keys": ["EMAIL_HOST"]})

    logs = [log.log_record for log in memory.get_finished_logs()]
    assert [log.body for log in logs] == ["spec.exported"]
    assert logs[0].attributes["plane.after"] == '{"keys": ["EMAIL_HOST"]}'
    assert logs[0].attributes["plane.actor.kind"] == "system"


def test_nothing_is_exported_without_a_collector(monkeypatch):
    monkeypatch.delenv("OTLP_ENDPOINT", raising=False)
    assert audit_export._audit_logger() is None


@pytest.mark.django_db
def test_membership_changes_and_workspace_settings_are_recorded(session_client, workspace, create_user):
    member = User.objects.create(email="colleague@plane.so", username="colleague")
    membership = WorkspaceMember.objects.create(workspace=workspace, member=member, role=15)
    project = Project.objects.create(name="Audit", identifier="AUD", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, workspace=workspace, role=20, is_active=True)
    seat = ProjectMember.objects.create(project=project, member=member, workspace=workspace, role=15, is_active=True)
    base = f"/api/workspaces/{workspace.slug}"

    assert session_client.patch(f"{base}/members/{membership.id}/", {"role": 5}, format="json").status_code == 200
    assert session_client.delete(f"{base}/projects/{project.id}/members/{seat.id}/").status_code == 204
    assert session_client.patch(f"{base}/", {"name": "Renamed"}, format="json").status_code == 200

    role = AuditEvent.objects.get(action="workspace_member.role_changed")
    assert (role.target_label, role.before, role.after) == ("colleague@plane.so", {"role": 15}, {"role": 5})
    removed = AuditEvent.objects.get(action="project_member.removed")
    assert (removed.workspace_id, removed.target_id) == (workspace.id, str(seat.id))
    renamed = AuditEvent.objects.get(action="workspace.updated")
    assert (renamed.before, renamed.after) == ({"name": "Test Workspace"}, {"name": "Renamed"})


@pytest.mark.django_db
def test_a_refused_sign_in_is_recorded_with_the_email_tried():
    AuthenticationException(error_code=5000, error_message="INCORRECT_PASSWORD", payload={"email": "who@plane.so"})
    event = AuditEvent.objects.get(action="auth.failed")
    assert (event.target_label, event.after, event.actor_kind) == (
        "who@plane.so",
        {"error": "INCORRECT_PASSWORD"},
        "system",
    )


@pytest.mark.django_db
def test_a_sign_in_is_recorded(create_user):
    request = RequestFactory().get("/", REMOTE_ADDR="192.0.2.10", HTTP_USER_AGENT="browser")
    SessionMiddleware(lambda _: None).process_request(request)
    user_login(request, create_user, is_app=True)
    event = AuditEvent.objects.get(action="user.signed_in")
    assert (event.actor_id, event.after, event.user_agent) == (create_user.id, {"to": "app"}, "browser")


@pytest.mark.django_db
def test_leaving_and_deleting_are_recorded(session_client, workspace, create_user):
    colleague = User.objects.create(email="leaver@plane.so", username="leaver")
    WorkspaceMember.objects.create(workspace=workspace, member=colleague, role=15)
    project = Project.objects.create(name="Gone", identifier="GON", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, workspace=workspace, role=20, is_active=True)
    leaver = APIClient()
    leaver.force_authenticate(user=colleague)

    assert leaver.post(f"/api/workspaces/{workspace.slug}/members/leave/").status_code == 204
    assert session_client.delete(f"/api/workspaces/{workspace.slug}/projects/{project.id}/").status_code == 204

    left = AuditEvent.objects.get(action="workspace_member.left")
    assert (left.actor_id, left.target_label) == (colleague.id, "leaver@plane.so")
    deleted = AuditEvent.objects.get(action="project.deleted")
    assert (deleted.target_id, deleted.target_label) == (str(project.id), "GON Gone")
