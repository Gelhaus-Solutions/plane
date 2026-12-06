# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.
# ruff: noqa: F811

"""Discovered-from (E31): a follow-up names the work item it came out of, and both sides show the link."""

import uuid

import pytest
from rest_framework import status

from plane.db.models import Issue, IssueRelation, Project, ProjectMember
from plane.tests.contract.api.test_mcp import bot, bot_client, tool  # noqa: F401
from plane.utils import bots
from plane.utils.issue_relation_mapper import get_actual_relation, get_inverse_relation

pytestmark = pytest.mark.contract


@pytest.fixture
def project(db, workspace, create_user, bot):
    project = Project.objects.create(name="Follow", identifier="FOL", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    bots.add_to_project(bot, project, 15)
    return project


@pytest.fixture
def origin(project):
    return Issue.objects.create(name="Migrate the billing tables", project=project)


@pytest.fixture
def items_url(workspace, project):
    return f"/api/v1/workspaces/{workspace.slug}/projects/{project.id}/work-items/"


def relations_url(items_url, issue):
    return f"{items_url}{issue.id}/relations/"


def test_the_two_names_read_the_one_stored_row():
    assert get_actual_relation("discovered") == get_actual_relation("discovered_from") == "discovered_from"
    assert get_inverse_relation("discovered_from") == "discovered"
    assert get_inverse_relation("discovered") == "discovered_from"


class TestCreate:
    @pytest.mark.django_db
    def test_a_follow_up_is_linked_to_where_it_came_from(self, api_key_client, items_url, origin):
        response = api_key_client.post(
            items_url, {"name": "Backfill the old rows", "discovered_from": str(origin.id)}, format="json"
        )
        assert response.status_code == status.HTTP_201_CREATED, response.content
        follow_up = Issue.objects.get(pk=response.json()["id"])
        row = IssueRelation.objects.get(issue=follow_up, related_issue=origin)
        assert row.relation_type == "discovered_from"

        found = api_key_client.get(relations_url(items_url, follow_up)).json()
        assert [item["issue_id"] for item in found["discovered_from"]] == [str(origin.id)]
        assert found["discovered"] == []
        seen_from_origin = api_key_client.get(relations_url(items_url, origin)).json()
        assert [item["issue_id"] for item in seen_from_origin["discovered"]] == [str(follow_up.id)]

    @pytest.mark.django_db
    def test_an_origin_that_does_not_exist_refuses_the_create(self, api_key_client, project, items_url):
        for value in (str(uuid.uuid4()), "not-an-id"):
            response = api_key_client.post(items_url, {"name": "Orphan", "discovered_from": value}, format="json")
            assert response.status_code == status.HTTP_400_BAD_REQUEST
            assert "discovered_from" in response.json()
        assert not Issue.objects.filter(project=project, name="Orphan").exists()

    @pytest.mark.django_db
    def test_a_create_without_an_origin_makes_no_relation(self, api_key_client, items_url):
        api_key_client.post(items_url, {"name": "Plain"}, format="json")
        assert not IssueRelation.objects.exists()


class TestRelationEndpoint:
    @pytest.mark.django_db
    def test_either_name_can_be_added_to_an_existing_item(self, api_key_client, project, items_url, origin):
        other = Issue.objects.create(name="Found on the way", project=project)

        response = api_key_client.post(
            relations_url(items_url, origin), {"relation_type": "discovered", "issues": [str(other.id)]}, format="json"
        )
        assert response.status_code == status.HTTP_201_CREATED, response.content
        row = IssueRelation.objects.get(issue=other, related_issue=origin)
        assert row.relation_type == "discovered_from"

        forward = Issue.objects.create(name="Found later", project=project)
        added = api_key_client.post(
            relations_url(items_url, forward),
            {"relation_type": "discovered_from", "issues": [str(origin.id)]},
            format="json",
        )
        assert added.status_code == status.HTTP_201_CREATED, added.content
        assert IssueRelation.objects.filter(issue=forward, related_issue=origin).exists()


class TestMcp:
    @pytest.mark.django_db
    def test_a_create_names_its_origin_by_key(self, bot_client, project, origin):
        key = f"{project.identifier}-{origin.sequence_id}"
        error, item = tool(
            bot_client,
            "workitem",
            action="create",
            project_id=str(project.id),
            name="Backfill",
            discovered_from=key,
        )
        assert not error, item
        assert IssueRelation.objects.filter(issue_id=item["id"], related_issue=origin).exists()

        error, relations = tool(
            bot_client, "workitem_relation", action="list", project_id=str(project.id), workitem_id=str(origin.id)
        )
        assert not error and [row["issue_id"] for row in relations["discovered"]] == [item["id"]]
