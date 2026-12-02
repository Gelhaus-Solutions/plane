# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Every God mode endpoint refuses a signed-in user who is not an instance admin, and anyone signed out (E03,
PLANE-62). The routes come from the URL configuration, so a new endpoint is covered the day it is added; one that
is meant to be open has to be named in OPEN."""

import re
import uuid

import pytest
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.views import APIView

from plane.license import urls as license_urls
from plane.license.models import Instance

pytestmark = pytest.mark.contract

METHODS = ("get", "post", "put", "patch", "delete")

# What a non-admin may call on purpose
OPEN = {
    ("", "get"),  # the instance's public settings, read by every app before sign-in
    ("admins/session/", "get"),  # answers whether the caller is an instance admin
    ("admins/sign-up-screen-visited/", "post"),  # the first-run screen was seen
}


def routes():
    """``(route, method)`` for every method of every API view under /api/instances/."""
    found = set()
    for pattern in license_urls.urlpatterns:
        view = getattr(pattern.callback, "cls", None)
        if view is None or not issubclass(view, APIView):
            continue  # the admin sign-in, sign-up and sign-out redirects are plain Django views
        allowed = pattern.callback.initkwargs.get("http_method_names", view.http_method_names)
        for method in METHODS:
            if method in allowed and hasattr(view, method):
                found.add((str(pattern.pattern), method))
    return sorted(found)


GUARDED = [route for route in routes() if route not in OPEN]


def url(route):
    return "/api/instances/" + re.sub(r"<(?:\w+:)?\w+>", str(uuid.uuid4()), route)


def call(client, route, method):
    if method in ("get", "delete"):
        return getattr(client, method)(url(route))
    return getattr(client, method)(url(route), {}, format="json")


@pytest.fixture
def instance(db):
    return Instance.objects.create(
        instance_name="Test",
        instance_id=str(uuid.uuid4()),
        current_version="1.0.0",
        last_checked_at=timezone.now(),
        is_setup_done=True,
    )


def test_the_open_routes_still_exist():
    assert OPEN <= set(routes())
    assert len(GUARDED) > 10


@pytest.mark.django_db
@pytest.mark.parametrize(("route", "method"), GUARDED, ids=[f"{method} {route}" for route, method in GUARDED])
def test_a_signed_in_user_who_is_not_an_instance_admin_is_refused(session_client, instance, route, method):
    response = call(session_client, route, method)
    assert response.status_code == 403, (route, method, response.status_code)


@pytest.mark.django_db
@pytest.mark.parametrize(("route", "method"), GUARDED, ids=[f"{method} {route}" for route, method in GUARDED])
def test_a_signed_out_caller_is_refused(instance, route, method):
    response = call(APIClient(), route, method)
    assert response.status_code in (401, 403), (route, method, response.status_code)
