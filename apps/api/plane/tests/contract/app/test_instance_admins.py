# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Promoting and demoting instance admins (E03, PLANE-57)."""

import uuid

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone

from plane.db.models import User
from plane.license.models import Instance, InstanceAdmin

pytestmark = pytest.mark.contract

URL = "/api/instances/admins/"


@pytest.fixture
def admin(db, create_user):
    instance = Instance.objects.create(
        instance_name="Test",
        instance_id=str(uuid.uuid4()),
        current_version="1.0.0",
        last_checked_at=timezone.now(),
        is_setup_done=True,
    )
    return InstanceAdmin.objects.create(instance=instance, user=create_user, role=20)


def person(email, **fields):
    return User.objects.create(email=email, username=uuid.uuid4().hex, **{"is_email_verified": True, **fields})


def listed(client):
    response = client.get(URL)
    assert response.status_code == 200, response.data
    return sorted(row["user_detail"]["email"] for row in response.data)


@pytest.mark.django_db
def test_promoting_by_email_shows_at_once_and_twice_is_once(session_client, admin):
    person("second@plane.so")
    assert listed(session_client) == ["test@plane.so"]

    first = session_client.post(URL, {"email": " Second@Plane.so "}, format="json")
    assert first.status_code == 201, first.data
    assert listed(session_client) == ["second@plane.so", "test@plane.so"]

    again = session_client.post(URL, {"email": "second@plane.so"}, format="json")
    assert again.status_code == 200 and again.data["id"] == first.data["id"]
    assert InstanceAdmin.objects.filter(user__email="second@plane.so").count() == 1


@pytest.mark.django_db
def test_only_an_active_person_with_an_account_is_promoted(session_client, admin):
    person("bot@plane.so", is_bot=True)
    person("gone@plane.so", is_active=False)
    person("fine@plane.so")
    refusals = {
        "missing": session_client.post(URL, {"email": "nobody@plane.so"}, format="json").status_code,
        "bot": session_client.post(URL, {"email": "bot@plane.so"}, format="json").status_code,
        "inactive": session_client.post(URL, {"email": "gone@plane.so"}, format="json").status_code,
        "role": session_client.post(URL, {"email": "fine@plane.so", "role": 5}, format="json").status_code,
        "no email": session_client.post(URL, {}, format="json").status_code,
    }
    assert refusals == {"missing": 404, "bot": 400, "inactive": 400, "role": 400, "no email": 400}
    assert listed(session_client) == ["test@plane.so"]


@pytest.mark.django_db
def test_demoting_keeps_the_last_admin_and_a_demoted_user_can_come_back(session_client, admin):
    assert session_client.delete(f"{URL}{admin.id}/").status_code == 409
    assert session_client.delete(f"{URL}{uuid.uuid4()}/").status_code == 404

    person("second@plane.so")
    second = session_client.post(URL, {"email": "second@plane.so"}, format="json").data
    assert listed(session_client) == ["second@plane.so", "test@plane.so"]
    assert session_client.delete(f"{URL}{second['id']}/").status_code == 204
    assert listed(session_client) == ["test@plane.so"]

    back = session_client.post(URL, {"email": "second@plane.so"}, format="json")
    assert back.status_code == 201, back.data
    assert listed(session_client) == ["second@plane.so", "test@plane.so"]


@pytest.mark.django_db
def test_a_row_soft_deleted_before_the_fix_is_brought_back(session_client, admin):
    user = person("old@plane.so")
    old = InstanceAdmin.objects.create(instance=admin.instance, user=user, role=20)
    InstanceAdmin.objects.filter(pk=old.pk).delete()

    response = session_client.post(URL, {"email": "old@plane.so"}, format="json")
    assert response.status_code == 201, response.data
    assert str(response.data["id"]) == str(old.id)
    assert listed(session_client) == ["old@plane.so", "test@plane.so"]


@pytest.mark.django_db
def test_the_break_glass_command_brings_back_a_demoted_admin(admin):
    user = person("old@plane.so")
    old = InstanceAdmin.objects.create(instance=admin.instance, user=user, role=20)
    InstanceAdmin.objects.filter(pk=old.pk).delete()

    call_command("create_instance_admin", "old@plane.so")
    assert InstanceAdmin.objects.filter(pk=old.pk).exists()
    with pytest.raises(CommandError, match="already an instance admin"):
        call_command("create_instance_admin", "old@plane.so")
