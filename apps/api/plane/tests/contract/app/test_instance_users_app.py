# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""God mode's users: filters and search for instance admins only, and one user's details without secrets."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from django.utils import timezone as django_timezone
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import APIToken, Session, User
from plane.license.models import Instance, InstanceAdmin
from plane.utils import bots

pytestmark = pytest.mark.contract

URL = "/api/instances/users/"


@pytest.fixture
def admin_client(db, create_user):
    instance = Instance.objects.create(
        instance_name="Test",
        instance_id=str(uuid.uuid4()),
        current_version="1.0.0",
        domain="http://localhost:8000",
        last_checked_at=django_timezone.now(),
        is_setup_done=True,
    )
    InstanceAdmin.objects.create(instance=instance, user=create_user, role=20)
    client = APIClient()
    client.force_authenticate(user=create_user)
    return client


@pytest.fixture
def people(db, workspace, create_user):
    carol = User.objects.create(email="carol@plane.so", username="carol", display_name="carol")
    User.objects.filter(pk=carol.pk).update(last_login_time=datetime(2026, 11, 1, 9, tzinfo=timezone.utc))
    bob = User.objects.create(email="bob@plane.so", username="bob", display_name="bob", is_active=False)
    bot = bots.create_bot(workspace, "Claude", created_by=create_user)
    return {"carol": carol, "bob": bob, "bot": bot.user}


def emails(client, **params):
    response = client.get(URL, params)
    assert response.status_code == status.HTTP_200_OK, response.data
    return {row["email"] for row in response.data["results"]}


@pytest.mark.django_db
def test_filters_and_search(admin_client, people, create_user):
    assert emails(admin_client, kind="bot") == {people["bot"].email}
    assert emails(admin_client, status="inactive") == {"bob@plane.so"}
    assert emails(admin_client, instance_admin="true") == {create_user.email}
    assert emails(admin_client, search="CAR") == {"carol@plane.so"}
    assert emails(admin_client, signed_in_after="2026-10-01", signed_in_before="2026-11-02") == {"carol@plane.so"}
    assert admin_client.get(URL, {"status": "gone"}).status_code == status.HTTP_400_BAD_REQUEST
    assert admin_client.get(URL, {"signed_in_after": "soon"}).status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_only_instance_admins_see_users(db, people):
    client = APIClient()
    client.force_authenticate(user=people["carol"])
    assert client.get(URL).status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_one_user_with_workspaces_sessions_and_tokens_but_no_secrets(admin_client, workspace, people):
    bot = people["bot"]
    token = APIToken.objects.create(user=bot, user_type=1, workspace=workspace, label="ci")
    Session.objects.create(
        session_key="live", session_data="x", user_id=str(bot.id), expire_date=django_timezone.now() + timedelta(days=1)
    )
    Session.objects.create(
        session_key="old", session_data="x", user_id=str(bot.id), expire_date=django_timezone.now() - timedelta(days=1)
    )

    response = admin_client.get(f"{URL}{bot.id}/")
    assert response.status_code == status.HTTP_200_OK, response.data
    data = response.data
    assert [row["slug"] for row in data["workspaces"]] == [workspace.slug]
    assert len(data["sessions"]) == 1 and "session_key" not in data["sessions"][0]
    assert [row["label"] for row in data["tokens"]] == ["ci"]
    assert token.token not in str(data)
    assert admin_client.get(f"{URL}{uuid.uuid4()}/").status_code == status.HTTP_404_NOT_FOUND
