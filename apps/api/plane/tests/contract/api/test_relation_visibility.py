# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The public API (and the MCP server built on it) names no related work item the caller may not open."""

import json

import pytest
from rest_framework import status

from plane.db.models import IssueRelation
from plane.tests.contract.app.test_relation_visibility_app import World

pytestmark = pytest.mark.contract

ITEM = "/api/v1/workspaces/{slug}/projects/{project_id}/work-items/{issue_id}/"


@pytest.fixture
def world(db, workspace, create_user):
    return World(workspace, create_user)


@pytest.mark.django_db
class TestRelationsOnThePublicAPI:
    def test_list(self, api_key_client, world):
        response = api_key_client.get(world.url(ITEM + "relations/"))

        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        world.assert_hides_secrets(body)
        assert [row["issue_id"] for row in body["relates_to"]] == [str(world.neighbour.id)]

    @pytest.mark.parametrize("relation_type", ["blocked_by", "blocking"])
    def test_create(self, api_key_client, world, relation_type):
        target = world.issue(world.open, "Visible target", world.other)
        secret = world.issue(world.hidden, "Secret target", world.other)

        response = api_key_client.post(
            world.url(ITEM + "relations/"),
            {"relation_type": relation_type, "issues": [str(secret.id), str(target.id)]},
            format="json",
        )

        assert response.status_code == status.HTTP_201_CREATED
        body = response.json()
        assert [row["name"] for row in body] == ["Visible target"]
        assert str(secret.id) not in json.dumps(body)
        assert not IssueRelation.objects.filter(issue=secret).exists()
        assert not IssueRelation.objects.filter(related_issue=secret).exists()

    def test_work_brief(self, api_key_client, world):
        response = api_key_client.get(world.url(ITEM + "brief/"))

        assert response.status_code == status.HTTP_200_OK
        relations = response.json()["relations"]
        world.assert_hides_secrets(relations)
        assert sorted(row["name"] for row in relations) == ["Visible neighbour", "Visible own item"]

    def test_activity(self, api_key_client, world):
        hidden = world.history("blocked_by", world.secret_blocker)[0]
        world.history("relates_to", world.neighbour)

        response = api_key_client.get(world.url(ITEM + "activities/"))

        assert response.status_code == status.HTTP_200_OK
        rows = response.json()["results"]
        world.assert_hides_secrets(rows)
        assert [row["new_value"] for row in rows] == [f"OPEN-{world.neighbour.sequence_id}"]

        response = api_key_client.get(world.url(ITEM + "activities/{pk}/", pk=hidden.id))

        world.assert_hides_secrets(response.content.decode())
