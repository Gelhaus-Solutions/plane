# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Relation types (E12): the built-in pairs as rows, a workspace's own types, and relations made and read by them on
the public API, the app API, PQL, the work brief and MCP."""

from unittest import mock

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import (
    APIToken,
    Issue,
    IssueRelation,
    IssueRelationType,
    Project,
    ProjectMember,
    State,
    User,
    WorkspaceMember,
)
from plane.tests.contract.api.test_mcp import tool
from plane.utils import bots
from plane.utils.relation_types import inverse_relation, inverse_relations, resolve_relation
from plane.utils.state_groups import default_states

pytestmark = pytest.mark.contract


@pytest.fixture(autouse=True)
def _no_side_effects(db):
    with (
        mock.patch("plane.api.views.issue.issue_activity"),
        mock.patch("plane.app.views.issue.relation.issue_activity"),
        mock.patch("plane.api.views.issue.base_host", return_value="http://testserver"),
        mock.patch("plane.app.views.issue.relation.base_host", return_value="http://testserver"),
    ):
        yield


@pytest.fixture
def project(db, workspace, create_user):
    project = Project.objects.create(name="Rel", identifier="REL", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    State.objects.bulk_create(default_states(project, create_user))
    return project


@pytest.fixture
def items(project):
    return [Issue.objects.create(name=name, project=project) for name in ("Fix", "Bug", "Other")]


def types_url(workspace, suffix=""):
    return f"/api/v1/workspaces/{workspace.slug}/relation-types/{suffix}"


def relations_url(workspace, project, issue):
    return f"/api/v1/workspaces/{workspace.slug}/projects/{project.id}/work-items/{issue.id}/relations/"


def define(client, workspace, **body):
    response = client.post(types_url(workspace), body, format="json")
    assert response.status_code == status.HTTP_201_CREATED, response.content
    return response.json()


def ids(rows):
    return sorted(row["issue_id"] for row in rows)


class TestDefinitions:
    @pytest.mark.django_db
    def test_built_in_pairs_are_rows(self, api_key_client, workspace):
        listed = api_key_client.get(types_url(workspace)).json()
        assert [(t["key"], t["inverse_key"], t["is_symmetric"], t["is_builtin"]) for t in listed] == [
            ("blocked_by", "blocking", False, True),
            ("relates_to", "relates_to", True, True),
            ("duplicate", "duplicate", True, True),
            ("start_before", "start_after", False, True),
            ("finish_before", "finish_after", False, True),
            ("implemented_by", "implements", False, True),
        ]
        assert api_key_client.get(types_url(workspace)).json() == listed  # made once
        builtin = listed[0]
        assert (
            api_key_client.patch(types_url(workspace, f"{builtin['id']}/"), {"name": "X"}, format="json").status_code
            == 400
        )
        assert api_key_client.delete(types_url(workspace, f"{builtin['id']}/")).status_code == 400

    @pytest.mark.django_db
    def test_custom_types(self, api_key_client, workspace):
        fixes = define(api_key_client, workspace, name="Fixes", inverse_name="Fixed by")
        assert (fixes["key"], fixes["inverse_key"], fixes["is_symmetric"], fixes["is_builtin"]) == (
            "fixes",
            "fixed_by",
            False,
            False,
        )
        twin = define(api_key_client, workspace, name="Twin of")
        assert (twin["key"], twin["inverse_key"], twin["is_symmetric"], twin["inverse_name"]) == (
            "twin_of",
            "twin_of",
            True,
            "Twin of",
        )

        for body in (
            {"name": "Blocking", "inverse_name": "Blocked"},  # a built-in name
            {"name": "Mends", "inverse_name": "Fixed by"},  # an inverse already used
            {"name": "Fixes", "inverse_name": "Other"},
            {"name": "Same", "inverse_name": "Same", "is_symmetric": False},
            {"name": "9 lives", "inverse_name": "Cat"},
            {"name": "Causes", "inverse_name": "", "is_symmetric": False},
            {"name": "Causes", "inverse_key": "caused_by", "is_symmetric": False},
        ):
            response = api_key_client.post(types_url(workspace), body, format="json")
            assert response.status_code == status.HTTP_400_BAD_REQUEST, (body, response.content)

        detail = types_url(workspace, f"{fixes['id']}/")
        edited = api_key_client.patch(detail, {"name": "Repairs", "color": "#22C55E"}, format="json")
        assert edited.status_code == 200 and (edited.json()["name"], edited.json()["key"]) == ("Repairs", "fixes")
        assert api_key_client.patch(detail, {"key": "mends"}, format="json").status_code == 400
        assert api_key_client.patch(detail, {"is_symmetric": True}, format="json").status_code == 400
        renamed = api_key_client.patch(
            types_url(workspace, f"{twin['id']}/"), {"name": "Same as"}, format="json"
        ).json()
        assert renamed["inverse_name"] == "Same as"

        assert api_key_client.delete(detail).status_code == status.HTTP_204_NO_CONTENT
        assert api_key_client.get(detail).status_code == status.HTTP_404_NOT_FOUND
        define(api_key_client, workspace, name="Fixes", inverse_name="Fixed by")  # the names are free again

    @pytest.mark.django_db
    def test_only_a_workspace_admin_changes_them(self, workspace):
        member = User.objects.create(email="member@plane.so", username="member")
        WorkspaceMember.objects.create(workspace=workspace, member=member, role=15)
        client = APIClient()
        client.credentials(HTTP_X_API_KEY=APIToken.objects.create(user=member, label="m").token)
        assert client.get(types_url(workspace)).status_code == status.HTTP_200_OK
        response = client.post(types_url(workspace), {"name": "Fixes", "inverse_name": "Fixed by"}, format="json")
        assert response.status_code == status.HTTP_403_FORBIDDEN


class TestRelations:
    @pytest.mark.django_db
    def test_a_custom_relation_reads_both_ways(self, api_key_client, workspace, project, items):
        fix, bug, other = items
        define(api_key_client, workspace, name="Fixes", inverse_name="Fixed by")
        made = api_key_client.post(
            relations_url(workspace, project, fix), {"relation_type": "fixes", "issues": [str(bug.id)]}, format="json"
        )
        assert made.status_code == status.HTTP_201_CREATED, made.content
        row = IssueRelation.objects.get()
        assert (row.issue_id, row.related_issue_id, row.relation_type) == (fix.id, bug.id, "fixes")

        mine = api_key_client.get(relations_url(workspace, project, fix)).json()
        assert ids(mine["fixes"]) == [str(bug.id)] and mine["fixed_by"] == []
        theirs = api_key_client.get(relations_url(workspace, project, bug)).json()
        assert ids(theirs["fixed_by"]) == [str(fix.id)] and theirs["fixes"] == []
        assert api_key_client.get(relations_url(workspace, project, other)).json()["fixes"] == []

        # Named by its inverse the row is stored the other way round
        api_key_client.post(
            relations_url(workspace, project, other),
            {"relation_type": "fixed_by", "issues": [str(fix.id)]},
            format="json",
        )
        assert IssueRelation.objects.filter(issue=fix, related_issue=other, relation_type="fixes").exists()

        unknown = api_key_client.post(
            relations_url(workspace, project, fix), {"relation_type": "mends", "issues": [str(other.id)]}, format="json"
        )
        assert unknown.status_code == status.HTTP_400_BAD_REQUEST

    @pytest.mark.django_db
    def test_a_symmetric_type_reads_the_same_from_both_items(self, api_key_client, workspace, project, items):
        fix, bug, _ = items
        define(api_key_client, workspace, name="Twin of")
        api_key_client.post(
            relations_url(workspace, project, fix), {"relation_type": "twin_of", "issues": [str(bug.id)]}, format="json"
        )
        for item, other in ((fix, bug), (bug, fix)):
            listed = api_key_client.get(relations_url(workspace, project, item)).json()
            assert ids(listed["twin_of"]) == [str(other.id)]

    @pytest.mark.django_db
    def test_the_built_in_directions_are_unchanged(self, api_key_client, workspace, project, items):
        fix, bug, _ = items
        for name, stored, swapped in (
            ("blocked_by", "blocked_by", False),
            ("blocking", "blocked_by", True),
            ("implements", "implemented_by", True),
        ):
            IssueRelation.objects.all().delete()
            api_key_client.post(
                relations_url(workspace, project, fix), {"relation_type": name, "issues": [str(bug.id)]}, format="json"
            )
            row = IssueRelation.objects.get()
            assert row.relation_type == stored
            assert (row.issue_id == bug.id) is swapped

    @pytest.mark.django_db
    def test_a_type_in_use_cannot_be_deleted(self, api_key_client, workspace, project, items):
        fix, bug, _ = items
        fixes = define(api_key_client, workspace, name="Fixes", inverse_name="Fixed by")
        api_key_client.post(
            relations_url(workspace, project, fix), {"relation_type": "fixes", "issues": [str(bug.id)]}, format="json"
        )
        listed = {t["key"]: t for t in api_key_client.get(types_url(workspace)).json()}
        assert (listed["fixes"]["in_use"], listed["blocked_by"]["in_use"]) == (1, None)
        refused = api_key_client.delete(types_url(workspace, f"{fixes['id']}/"))
        assert refused.status_code == status.HTTP_409_CONFLICT and refused.json()["in_use"] == 1

    @pytest.mark.django_db
    def test_the_app_api_makes_and_lists_them(self, session_client, api_key_client, workspace, project, items):
        fix, bug, _ = items
        define(api_key_client, workspace, name="Fixes", inverse_name="Fixed by")
        base = f"/api/workspaces/{workspace.slug}/projects/{project.id}/issues"
        made = session_client.post(
            f"{base}/{bug.id}/issue-relation/", {"relation_type": "fixed_by", "issues": [str(fix.id)]}, format="json"
        )
        assert made.status_code == status.HTTP_201_CREATED, made.content
        row = IssueRelation.objects.get()
        assert (row.issue_id, row.related_issue_id, row.relation_type) == (fix.id, bug.id, "fixes")
        listed = session_client.get(f"{base}/{bug.id}/issue-relation/").json()
        assert [r["id"] for r in listed["fixed_by"]] == [str(fix.id)] and listed["fixes"] == []
        bad = session_client.post(
            f"{base}/{bug.id}/issue-relation/", {"relation_type": "mends", "issues": [str(fix.id)]}, format="json"
        )
        assert bad.status_code == status.HTTP_400_BAD_REQUEST


class TestReaders:
    @pytest.mark.django_db
    def test_names_and_inverses(self, api_key_client, workspace):
        define(api_key_client, workspace, name="Fixes", inverse_name="Fixed by")
        define(api_key_client, workspace, name="Twin of")
        assert resolve_relation(workspace.id, "fixed_by") == ("fixes", True)
        assert resolve_relation(workspace.id, "fixes") == ("fixes", False)
        assert resolve_relation(workspace.id, "twin_of") == ("twin_of", False)
        assert resolve_relation(workspace.id, "start_after") == ("start_before", True)
        assert resolve_relation(workspace.id, "nope") is None
        assert (inverse_relation(workspace.id, "fixes"), inverse_relation(workspace.id, "fixed_by")) == (
            "fixed_by",
            "fixes",
        )
        assert inverse_relation(workspace.id, "blocked_by") == "blocking"
        assert inverse_relation(workspace.id, "relates_to") == "relates_to"
        assert inverse_relations(workspace.id)["fixes"] == "fixed_by"
        # Another workspace never sees them
        assert resolve_relation("00000000-0000-0000-0000-000000000000", "fixes") is None

    @pytest.mark.django_db
    def test_pql_related(self, api_key_client, workspace, project, items):
        fix, bug, other = items
        define(api_key_client, workspace, name="Fixes", inverse_name="Fixed by")
        IssueRelation.objects.create(issue=fix, related_issue=bug, relation_type="fixes", project=project)
        url = f"/api/v1/workspaces/{workspace.slug}/projects/{project.id}/work-items/"

        def pql(query):
            response = api_key_client.get(url, {"pql": query})
            assert response.status_code == 200, response.content
            return [r["name"] for r in response.json()["results"]]

        assert pql('related("fixes", "REL-2")') == ["Fix"]  # the items that fix the Bug
        assert pql('related("fixed_by", "REL-1")') == ["Bug"]
        assert api_key_client.get(url, {"pql": 'related("mends", "REL-1")'}).status_code == 400
        assert other.name == "Other"

    @pytest.mark.django_db
    def test_the_work_brief_names_the_other_side(self, api_key_client, workspace, project, items):
        fix, bug, _ = items
        define(api_key_client, workspace, name="Fixes", inverse_name="Fixed by")
        IssueRelation.objects.create(issue=fix, related_issue=bug, relation_type="fixes", project=project)
        from plane.utils.work_brief import _relations

        assert [r["relation"] for r in _relations(fix)] == ["fixes"]
        assert [r["relation"] for r in _relations(bug)] == ["fixed_by"]


class TestMCP:
    @pytest.fixture
    def admin_client(self, workspace, project):
        admin = bots.create_bot(workspace, "Admin", role=20)
        bots.add_to_project(admin, project, 20)
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Bearer " + bots.issue_token(admin, label="a").token)
        return client

    @pytest.mark.django_db
    def test_definitions_and_relations(self, admin_client, workspace, project, items):
        fix, bug, _ = items
        error, listed = tool(admin_client, "workitem_relation", action="list_definitions")
        assert not error and [d["key"] for d in listed][:2] == ["blocked_by", "relates_to"]
        error, made = tool(
            admin_client,
            "workitem_relation",
            action="create_definition",
            name="Fixes",
            inward="Fixed by",
            color="#22C55E",
        )
        assert not error and (made["key"], made["inverse_key"], made["color"]) == ("fixes", "fixed_by", "#22C55E")
        error, edited = tool(
            admin_client, "workitem_relation", action="update_definition", definition_id=made["id"], name="Repairs"
        )
        assert not error and (edited["name"], edited["key"]) == ("Repairs", "fixes")

        where = {"project_id": str(project.id), "workitem_id": str(fix.id)}
        error, result = tool(
            admin_client,
            "workitem_relation",
            action="create",
            relation_type="fixes",
            workitem_ids=[str(bug.id)],
            **where,
        )
        assert not error, result
        error, result = tool(
            admin_client,
            "workitem_relation",
            action="create",
            relation_definition_label="fixed by",
            workitem_ids=[str(items[2].id)],
            **where,
        )
        assert not error, result  # fix is fixed by Other: the row reads Other fixes Fix
        assert IssueRelation.objects.filter(issue=items[2], related_issue=fix, relation_type="fixes").exists()
        error, relations = tool(admin_client, "workitem_relation", action="list", **where)
        assert (
            not error and ids(relations["fixes"]) == [str(bug.id)] and ids(relations["fixed_by"]) == [str(items[2].id)]
        )

        error, message = tool(admin_client, "workitem_relation", action="delete_definition", definition_id=made["id"])
        assert error and "use this type" in message
        error, message = tool(
            admin_client,
            "workitem_relation",
            action="create",
            relation_definition_label="nope",
            workitem_ids=["x"],
            **where,
        )
        assert error and "No relation definition matches" in message
        assert IssueRelationType.objects.filter(workspace=workspace, is_builtin=False).count() == 1
