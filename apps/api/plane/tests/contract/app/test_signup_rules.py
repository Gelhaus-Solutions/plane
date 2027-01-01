# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Instance rules for new accounts (E03, PLANE-60): allowed sign-up domains and the default workspace."""

import uuid

import pytest
from django.core.cache import cache
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from plane.authentication.utils.signup_rules import allowed_domains
from plane.db.models import User, WorkspaceMember, WorkspaceMemberInvite
from plane.license.models import Instance

pytestmark = pytest.mark.contract

PASSWORD = "Correct-Horse-Battery-Staple-42"


@pytest.fixture(autouse=True)
def instance(db):
    cache.delete_pattern("throttle_authentication_*")
    yield Instance.objects.create(
        instance_name="Test",
        instance_id=str(uuid.uuid4()),
        current_version="1.0.0",
        domain="http://localhost:8000",
        last_checked_at=timezone.now(),
        is_setup_done=True,
    )
    cache.delete_pattern("throttle_authentication_*")


def sign_up(email, **data):
    client = Client(HTTP_USER_AGENT="Mozilla/5.0")
    return client.post(reverse("sign-up"), {"email": email, "password": PASSWORD, **data}, follow=False)


def test_the_domain_list_is_read_loosely(monkeypatch):
    monkeypatch.setenv("SIGNUP_ALLOWED_DOMAINS", " @Gelhaus.test, example.org.\nexample.org,, ")
    assert allowed_domains() == ["example.org", "gelhaus.test"]
    monkeypatch.setenv("SIGNUP_ALLOWED_DOMAINS", "")
    assert allowed_domains() == []


@pytest.mark.django_db
def test_only_allowed_domains_sign_up_unless_invited(monkeypatch, workspace):
    monkeypatch.setenv("SIGNUP_ALLOWED_DOMAINS", "gelhaus.test")

    refused = sign_up("someone@elsewhere.test")
    assert refused.status_code == 302 and "SIGNUP_DISABLED" in refused.url
    assert not User.objects.filter(email="someone@elsewhere.test").exists()

    allowed = sign_up("someone@gelhaus.test")
    assert allowed.status_code == 302 and "error_code" not in allowed.url
    assert User.objects.filter(email="someone@gelhaus.test").exists()

    WorkspaceMemberInvite.objects.create(workspace=workspace, email="guest@elsewhere.test", token="t", role=5)
    # An invited address alone proves nothing: whoever signs up with it must carry the invite link's token
    unproven = sign_up("guest@elsewhere.test")
    assert "SIGNUP_DISABLED" in unproven.url
    assert not User.objects.filter(email="guest@elsewhere.test").exists()

    invited = sign_up("guest@elsewhere.test", next_path="/workspace-invitations/?slug=w&token=t")
    assert "error_code" not in invited.url
    assert User.objects.filter(email="guest@elsewhere.test").exists()


@pytest.mark.django_db
def test_a_new_user_joins_the_default_workspace_as_a_member(monkeypatch, workspace):
    monkeypatch.setenv("DEFAULT_WORKSPACE_SLUG", workspace.slug)
    response = sign_up("new@gelhaus.test")
    assert "error_code" not in response.url
    member = WorkspaceMember.objects.get(workspace=workspace, member__email="new@gelhaus.test")
    assert (member.role, member.is_active) == (15, True)

    monkeypatch.setenv("DEFAULT_WORKSPACE_SLUG", "no-such-workspace")
    response = sign_up("other@gelhaus.test")
    assert "error_code" not in response.url
    assert not WorkspaceMember.objects.filter(member__email="other@gelhaus.test").exists()
