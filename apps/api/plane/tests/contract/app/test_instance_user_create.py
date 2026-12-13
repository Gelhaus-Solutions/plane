# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""God mode creates a user (E03, PLANE-55): email and names, a password or a mail, onboarding skipped on request."""

import uuid
from unittest.mock import patch

import pytest
from django.utils import timezone

from plane.db.models import Profile, User
from plane.license.models import Instance, InstanceAdmin

pytestmark = pytest.mark.contract

URL = "/api/instances/users/"
PASSWORD = "Correct-Horse-Battery-Staple-42"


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


@pytest.mark.django_db
def test_a_user_with_a_password_and_onboarding_done(session_client, god):
    body = {"email": " Ada@Plane.so ", "first_name": "Ada", "password": PASSWORD, "skip_onboarding": True}
    response = session_client.post(URL, body, format="json")
    assert response.status_code == 201, response.data
    assert (response.data["email"], response.data["display_name"], response.data["sent"]) == (
        "ada@plane.so",
        "ada",
        None,
    )
    user = User.objects.get(email="ada@plane.so")
    assert user.check_password(PASSWORD) and not user.is_password_autoset
    profile = Profile.objects.get(user=user)
    assert profile.is_onboarded and all(profile.onboarding_step.values())

    assert session_client.post(URL, {"email": "ada@plane.so"}, format="json").status_code == 409


@pytest.mark.django_db
@patch("plane.license.api.views.user.forgot_password.delay")
def test_a_user_who_sets_their_own_password_from_a_mail(mail, session_client, god):
    response = session_client.post(URL, {"email": "bo@plane.so", "send": "reset_link"}, format="json")
    assert response.status_code == 201, response.data
    assert response.data["sent"] == "reset_link"
    assert mail.call_args.args[1] == "bo@plane.so"
    user = User.objects.get(email="bo@plane.so")
    assert user.is_password_autoset
    assert not Profile.objects.get(user=user).is_onboarded


@pytest.mark.django_db
def test_bad_input_creates_nobody(session_client, god):
    refusals = {
        "email": session_client.post(URL, {"email": "not-an-email"}, format="json").status_code,
        "weak password": session_client.post(
            URL, {"email": "c@plane.so", "password": "abc"}, format="json"
        ).status_code,
        "send": session_client.post(URL, {"email": "c@plane.so", "send": "carrier-pigeon"}, format="json").status_code,
        "unknown field": session_client.post(URL, {"email": "c@plane.so", "is_bot": True}, format="json").status_code,
        "url name": session_client.post(
            URL, {"email": "c@plane.so", "first_name": "https://evil.test"}, format="json"
        ).status_code,
    }
    assert refusals == dict.fromkeys(refusals, 400)
    assert not User.objects.filter(email="c@plane.so").exists()


@pytest.mark.django_db
def test_only_an_instance_admin_creates_users(session_client):
    assert session_client.post(URL, {"email": "d@plane.so"}, format="json").status_code == 403
    assert not User.objects.filter(email="d@plane.so").exists()
