# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""A saved view's query is PQL: sent as pql, or as chips or old flat filters and written out as PQL."""

import pytest
from rest_framework import status

from plane.db.models import IssueView, Project, ProjectMember

ID = "11111111-1111-1111-1111-111111111111"


@pytest.fixture
def project(db, workspace, create_user):
    project = Project.objects.create(name="Views", identifier="VPQ", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    return project


@pytest.fixture(params=["workspace", "project"])
def urls(request, workspace, project):
    """The list URL and a detail URL builder, for workspace views and for project views."""
    base = f"/api/workspaces/{workspace.slug}"
    if request.param == "project":
        base += f"/projects/{project.id}"
    return f"{base}/views/", lambda pk: f"{base}/views/{pk}/"


def create(client, urls, **body):
    return client.post(urls[0], {"name": "View", **body}, format="json")


@pytest.mark.contract
@pytest.mark.django_db
class TestCreate:
    def test_a_view_starts_without_a_query(self, session_client, urls):
        response = create(session_client, urls)
        assert response.status_code == status.HTTP_201_CREATED
        assert response.json()["pql"] == ""

    def test_stores_pql(self, session_client, urls):
        query = 'priority IN ("high", "urgent") AND assignee = currentUser()'
        response = create(session_client, urls, pql=f"  {query}  ")
        assert response.status_code == status.HTTP_201_CREATED
        assert response.json()["pql"] == query
        assert IssueView.objects.get(pk=response.json()["id"]).pql == query

    def test_a_query_that_does_not_parse_is_refused_with_its_position(self, session_client, urls):
        response = create(session_client, urls, pql="priority = high")
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        error = response.json()["pql"]
        assert error["code"] == "unquoted_value"
        assert error["position"] == 11
        assert not IssueView.objects.filter(name="View").exists()

    def test_a_query_that_does_not_compile_is_refused(self, session_client, urls):
        response = create(session_client, urls, pql='stateGroup = "nowhere"')
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "pql" in response.json()

    def test_chips_are_written_out_as_pql(self, session_client, urls):
        chips = {"and": [{"priority__in": "high,urgent"}, {"state_group": "started"}]}
        response = create(session_client, urls, rich_filters=chips)
        assert response.status_code == status.HTTP_201_CREATED
        body = response.json()
        assert body["pql"] == 'priority IN ("high", "urgent") AND stateGroup = "started"'
        assert body["rich_filters"] == chips

    def test_old_flat_filters_are_converted(self, session_client, urls):
        response = create(session_client, urls, filters={"priority": ["high"], "assignees": [ID]})
        assert response.status_code == status.HTTP_201_CREATED
        body = response.json()
        assert body["pql"] == f'priority IN ("high") AND assignee IN ("{ID}")'
        assert body["rich_filters"] == {"and": [{"priority__in": "high"}, {"assignee_id__in": ID}]}
        assert body["filters"] == {"priority": ["high"], "assignees": [ID]}

    def test_old_filters_with_a_relative_date(self, session_client, urls):
        response = create(session_client, urls, filters={"target_date": ["2_weeks;after;fromnow"]})
        assert response.json()["pql"] == "dueDate >= daysFromNow(14)"

    def test_pql_and_chips_together_are_refused(self, session_client, urls):
        response = create(session_client, urls, pql='priority = "high"', rich_filters={"priority": "low"})
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "pql" in response.json()

    def test_pql_and_old_filters_together_are_refused(self, session_client, urls):
        response = create(session_client, urls, pql='priority = "high"', filters={"priority": ["low"]})
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_chips_with_a_field_that_has_no_pql_are_refused(self, session_client, urls):
        response = create(session_client, urls, rich_filters={"sequence_id": 4})
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "rich_filters" in response.json()

    def test_old_filters_with_a_bad_date_are_refused(self, session_client, urls):
        response = create(session_client, urls, filters={"target_date": ["soon;after"]})
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "filters" in response.json()


@pytest.mark.contract
@pytest.mark.django_db
class TestUpdate:
    def make(self, client, urls, **body):
        return create(client, urls, **body).json()["id"]

    def patch(self, client, urls, pk, **body):
        return client.patch(urls[1](pk), body, format="json")

    def test_a_new_query_replaces_the_chips(self, session_client, urls):
        pk = self.make(session_client, urls, rich_filters={"priority": "low"})
        response = self.patch(session_client, urls, pk, pql='stateGroup = "started"')
        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        assert body["pql"] == 'stateGroup = "started"'
        assert body["rich_filters"] == {}
        assert body["filters"] == {}

    def test_new_chips_replace_the_query(self, session_client, urls):
        pk = self.make(session_client, urls, pql='stateGroup = "started"')
        response = self.patch(session_client, urls, pk, rich_filters={"priority": "urgent"})
        assert response.json()["pql"] == 'priority = "urgent"'

    def test_new_old_filters_replace_the_chips_and_the_query(self, session_client, urls):
        pk = self.make(session_client, urls, rich_filters={"priority": "low"})
        response = self.patch(session_client, urls, pk, filters={"priority": ["urgent"]})
        body = response.json()
        assert body["pql"] == 'priority IN ("urgent")'
        assert body["rich_filters"] == {"priority__in": "urgent"}

    def test_clearing_the_query_clears_everything(self, session_client, urls):
        pk = self.make(session_client, urls, filters={"priority": ["urgent"]})
        response = self.patch(session_client, urls, pk, pql="")
        body = response.json()
        assert (body["pql"], body["rich_filters"], body["filters"]) == ("", {}, {})

    def test_emptied_chips_clear_the_query(self, session_client, urls):
        pk = self.make(session_client, urls, rich_filters={"priority": "low"})
        response = self.patch(session_client, urls, pk, rich_filters={})
        assert response.json()["pql"] == ""

    def test_a_rename_leaves_the_query(self, session_client, urls):
        pk = self.make(session_client, urls, pql='priority = "high"')
        response = self.patch(session_client, urls, pk, name="Renamed")
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["pql"] == 'priority = "high"'

    def test_a_bad_query_leaves_the_view_as_it_was(self, session_client, urls):
        pk = self.make(session_client, urls, pql='priority = "high"')
        response = self.patch(session_client, urls, pk, pql="priority =")
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert IssueView.objects.get(pk=pk).pql == 'priority = "high"'

    def test_the_query_is_returned_by_list_and_retrieve(self, session_client, urls):
        pk = self.make(session_client, urls, pql='priority = "high"')
        assert session_client.get(urls[1](pk)).json()["pql"] == 'priority = "high"'
        assert [view["pql"] for view in session_client.get(urls[0]).json()] == ['priority = "high"']
