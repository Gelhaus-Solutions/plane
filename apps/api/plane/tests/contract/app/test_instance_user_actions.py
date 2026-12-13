# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""God mode actions on one user (E03, PLANE-56): edit names, deactivate, reactivate, sign out, password reset."""

import uuid
from unittest.mock import patch

import pytest
from django.utils import timezone

from plane.db.models import Project, ProjectMember, Session, User, WorkspaceMember, WorkspaceMemberInvite
from plane.license.models import Instance, InstanceAdmin

pytestmark = pytest.mark.contract


@pytest.fixture
def god(db, create_user):
    instance = Instance.objects.create(
        instance_name="Test",
        instance_id=str(uuid.uuid4()),
        current_version="1.0.0",
        last_checked_at=timezone.now(),
        is_setup_done=True,
    )
    return InstanceAdmin.objects.create(instance=instance, user=create_user, role=20)


@pytest.fixture
def person(db, workspace):
    user = User.objects.create(email="person@plane.so", username="person", display_name="person")
    WorkspaceMember.objects.create(workspace=workspace, member=user, role=15)
    project = Project.objects.create(name="Shared", identifier="SHR", workspace=workspace)
    ProjectMember.objects.create(project=project, member=user, role=15, is_active=True)
    return user


def url(user, action):
    return f"/api/instances/users/{user.id}/{action}/"


def session_of(user):
    Session.objects.create(
        session_key=uuid.uuid4().hex, session_data="", expire_date=timezone.now(), user_id=str(user.id)
    )


@pytest.mark.django_db
def test_names_are_edited_and_nothing_else(session_client, god, person):
    response = session_client.patch(
        url(person, "profile"), {"first_name": " Ada ", "display_name": "ada"}, format="json"
    )
    assert response.status_code == 200, response.data
    person.refresh_from_db()
    assert (person.first_name, person.display_name) == ("Ada", "ada")
    refused = {
        "email": session_client.patch(url(person, "profile"), {"email": "x@plane.so"}, format="json").status_code,
        "empty name": session_client.patch(url(person, "profile"), {"display_name": " "}, format="json").status_code,
        "url": session_client.patch(
            url(person, "profile"), {"last_name": "https://evil.test"}, format="json"
        ).status_code,
    }
    assert refused == {"email": 400, "empty name": 400, "url": 400}


@pytest.mark.django_db
def test_deactivating_ends_access_and_reactivating_lets_them_sign_in(session_client, god, workspace, person):
    session_of(person)
    WorkspaceMemberInvite.objects.create(workspace=workspace, email=person.email, token="t", role=5)

    response = session_client.post(url(person, "deactivate"))
    assert response.status_code == 200, response.data
    person.refresh_from_db()
    assert not person.is_active and person.last_logout_time is not None
    assert not WorkspaceMember.objects.filter(member=person, is_active=True).exists()
    assert not ProjectMember.objects.filter(member=person, is_active=True).exists()
    assert not Session.objects.filter(user_id=str(person.id)).exists()
    assert not WorkspaceMemberInvite.objects.filter(email=person.email).exists()

    assert session_client.post(url(person, "reactivate")).status_code == 200
    person.refresh_from_db()
    assert person.is_active
    assert not WorkspaceMember.objects.filter(member=person, is_active=True).exists()


@pytest.mark.django_db
def test_an_instance_admin_or_an_only_admin_is_not_deactivated(session_client, god, workspace, create_user, person):
    assert session_client.post(url(create_user, "deactivate")).status_code == 409

    lonely = Project.objects.create(name="Lonely", identifier="LON", workspace=workspace)
    ProjectMember.objects.create(project=lonely, member=person, role=20, is_active=True)
    ProjectMember.objects.create(project=lonely, member=create_user, role=15, is_active=True)
    response = session_client.post(url(person, "deactivate"))
    assert response.status_code == 409
    assert response.data["projects"] == ["LON"]
    person.refresh_from_db()
    assert person.is_active


@pytest.mark.django_db
def test_signing_out_ends_every_session_of_that_user_only(session_client, god, create_user, person):
    session_of(person)
    session_of(person)
    session_of(create_user)
    response = session_client.post(url(person, "sign-out"))
    assert response.status_code == 200 and response.data["signed_out"] == 2
    assert Session.objects.filter(user_id=str(create_user.id)).count() == 1


@pytest.mark.django_db
@patch("plane.license.api.views.user_actions.forgot_password.delay")
def test_a_password_reset_link_is_mailed(mail, session_client, god, person, monkeypatch):
    monkeypatch.setenv("EMAIL_HOST", "")
    assert session_client.post(url(person, "password-reset")).status_code == 400
    mail.assert_not_called()

    monkeypatch.setenv("EMAIL_HOST", "mail.example.test")
    response = session_client.post(url(person, "password-reset"))
    assert response.status_code == 202 and response.data["sent_to"] == person.email
    assert mail.call_args.args[1] == person.email


@pytest.mark.django_db
def test_unknown_users_and_bots_are_not_found(session_client, god):
    bot = User.objects.create(email="bot@plane.so", username="bot", is_bot=True)
    for target in (bot, User(id=uuid.uuid4())):
        assert session_client.post(url(target, "sign-out")).status_code == 404
