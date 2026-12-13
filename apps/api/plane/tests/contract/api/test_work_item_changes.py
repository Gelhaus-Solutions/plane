# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The change feed (E32): work items that changed after a cursor, per workspace and per project, and the updated_at
filter that works to the second."""

import datetime
from unittest.mock import patch

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import (
    APIToken,
    Issue,
    Project,
    ProjectMember,
    State,
    User,
    WorkspaceMember,
)
from plane.utils.state_groups import default_states

pytestmark = pytest.mark.contract

LONG_AGO = datetime.timedelta(hours=1)


def make_project(workspace, user, identifier, **extra):
    project = Project.objects.create(
        name=identifier, identifier=identifier, workspace=workspace, created_by=user, **extra
    )
    ProjectMember.objects.create(project=project, member=user, role=20, is_active=True)
    State.objects.bulk_create(default_states(project))
    return project


@pytest.fixture
def project(db, workspace, create_user):
    return make_project(workspace, create_user, "FD")


def stamp(issue, moment):
    Issue.all_objects.filter(pk=issue.pk).update(updated_at=moment)


def item(project, name, moment=None):
    issue = Issue.objects.create(name=name, project=project)
    stamp(issue, moment or timezone.now() - LONG_AGO)
    return issue


def workspace_feed(workspace, **query):
    return f"/api/v1/workspaces/{workspace.slug}/work-items/changes/" + params(query)


def project_feed(workspace, project, **query):
    return f"/api/v1/workspaces/{workspace.slug}/projects/{project.id}/work-items/changes/" + params(query)


def params(query):
    return "?" + "&".join(f"{key}={value}" for key, value in query.items()) if query else ""


def names(response):
    return [result["object"]["name"] for result in response.json()["results"] if result["object"]]


def start(client, url_of):
    """A cursor from a long time ago."""
    since = (timezone.now() - 2 * LONG_AGO).isoformat().replace("+00:00", "Z")
    return client.get(url_of(since=since.replace("+", "%2B")))


@pytest.mark.django_db
class TestFeedStart:
    def test_no_cursor_starts_at_now_and_returns_nothing(self, api_key_client, workspace, project):
        item(project, "Old")

        response = api_key_client.get(workspace_feed(workspace))

        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        assert body["results"] == [] and body["has_more"] is False and body["next_cursor"]

    def test_the_first_cursor_sees_what_changes_after_it(self, api_key_client, workspace, project):
        cursor = api_key_client.get(workspace_feed(workspace)).json()["next_cursor"]
        item(project, "Later", timezone.now() - datetime.timedelta(seconds=1))

        # Held back while a late commit could still slip behind the cursor
        assert api_key_client.get(workspace_feed(workspace, cursor=cursor)).json()["results"] == []
        with patch("plane.api.views.work_item_changes.SETTLE", datetime.timedelta(0)):
            response = api_key_client.get(workspace_feed(workspace, cursor=cursor))

        assert names(response) == ["Later"]

    def test_since_starts_in_the_past(self, api_key_client, workspace, project):
        item(project, "Old")

        response = start(api_key_client, lambda **q: workspace_feed(workspace, **q))

        assert names(response) == ["Old"]

    def test_a_bad_cursor_since_or_limit_is_a_400(self, api_key_client, workspace):
        assert api_key_client.get(workspace_feed(workspace, cursor="nonsense")).status_code == 400
        assert api_key_client.get(workspace_feed(workspace, since="yesterday")).status_code == 400
        assert api_key_client.get(workspace_feed(workspace, since="2026-12-06T10:00:00")).status_code == 400
        assert api_key_client.get(workspace_feed(workspace, limit="many")).status_code == 400


@pytest.mark.django_db
class TestCursors:
    def test_pages_follow_one_another_without_gaps_or_repeats(self, api_key_client, workspace, project):
        base = timezone.now() - LONG_AGO
        for number in range(5):
            item(project, f"Item {number}", base + datetime.timedelta(seconds=number))

        first = start(api_key_client, lambda **q: workspace_feed(workspace, limit=2, **q)).json()
        second = api_key_client.get(workspace_feed(workspace, limit=2, cursor=first["next_cursor"])).json()
        third = api_key_client.get(workspace_feed(workspace, limit=2, cursor=second["next_cursor"])).json()

        assert [r["object"]["name"] for r in first["results"]] == ["Item 0", "Item 1"] and first["has_more"] is True
        assert [r["object"]["name"] for r in second["results"]] == ["Item 2", "Item 3"] and second["has_more"] is True
        assert [r["object"]["name"] for r in third["results"]] == ["Item 4"] and third["has_more"] is False

    def test_rows_with_the_same_timestamp_are_split_by_id(self, api_key_client, workspace, project):
        moment = timezone.now() - LONG_AGO
        for number in range(3):
            item(project, f"Tie {number}", moment)

        seen = []
        response = start(api_key_client, lambda **q: workspace_feed(workspace, limit=1, **q)).json()
        while True:
            seen += [r["id"] for r in response["results"]]
            if not response["has_more"]:
                break
            response = api_key_client.get(workspace_feed(workspace, limit=1, cursor=response["next_cursor"])).json()

        assert len(seen) == 3 and len(set(seen)) == 3

    def test_an_empty_page_keeps_the_cursor(self, api_key_client, workspace, project):
        item(project, "Only")
        first = start(api_key_client, lambda **q: workspace_feed(workspace, **q)).json()

        again = api_key_client.get(workspace_feed(workspace, cursor=first["next_cursor"])).json()

        assert again["results"] == [] and again["next_cursor"] == first["next_cursor"]

    def test_an_item_changed_twice_comes_once_as_it_is_now(self, api_key_client, workspace, project):
        issue = item(project, "Before")
        cursor = start(api_key_client, lambda **q: workspace_feed(workspace, **q)).json()["next_cursor"]
        Issue.all_objects.filter(pk=issue.pk).update(
            name="Middle", updated_at=timezone.now() - datetime.timedelta(minutes=5)
        )
        Issue.all_objects.filter(pk=issue.pk).update(
            name="After", updated_at=timezone.now() - datetime.timedelta(minutes=4)
        )

        response = api_key_client.get(workspace_feed(workspace, cursor=cursor))

        assert names(response) == ["After"]

    def test_the_limit_is_clamped(self, api_key_client, workspace, project):
        item(project, "One")

        assert start(api_key_client, lambda **q: workspace_feed(workspace, limit=0, **q)).json()["results"] != []
        assert start(api_key_client, lambda **q: workspace_feed(workspace, limit=100000, **q)).status_code == 200

    def test_rows_still_inside_the_settle_window_wait(self, api_key_client, workspace, project):
        item(project, "Fresh", timezone.now())

        response = start(api_key_client, lambda **q: workspace_feed(workspace, **q))

        assert response.json()["results"] == []

    def test_fields_narrow_the_object(self, api_key_client, workspace, project):
        item(project, "Narrow")

        response = start(api_key_client, lambda **q: workspace_feed(workspace, fields="name", **q))

        assert response.json()["results"][0]["object"] == {"name": "Narrow"}


@pytest.mark.django_db
class TestDeletes:
    def test_a_deleted_item_comes_as_a_tombstone(self, api_key_client, workspace, project):
        issue = item(project, "Gone")
        with patch("plane.db.mixins.soft_delete_related_objects.delay"):
            issue.delete()
        stamp(issue, timezone.now() - LONG_AGO)
        Issue.all_objects.filter(pk=issue.pk).update(deleted_at=timezone.now() - datetime.timedelta(minutes=10))

        results = start(api_key_client, lambda **q: workspace_feed(workspace, **q)).json()["results"]

        assert [(r["id"], r["action"], r["object"]) for r in results] == [(str(issue.id), "delete", None)]

    def test_a_queryset_delete_is_seen_though_updated_at_did_not_move(self, api_key_client, workspace, project):
        issue = item(project, "Bulk gone")
        cursor = start(api_key_client, lambda **q: workspace_feed(workspace, **q)).json()["next_cursor"]
        Issue.objects.filter(pk=issue.pk).update(deleted_at=timezone.now() - datetime.timedelta(minutes=10))

        results = api_key_client.get(workspace_feed(workspace, cursor=cursor)).json()["results"]

        assert [(r["id"], r["action"]) for r in results] == [(str(issue.id), "delete")]

    def test_live_items_are_upserts(self, api_key_client, workspace, project):
        item(project, "Live")

        results = start(api_key_client, lambda **q: workspace_feed(workspace, **q)).json()["results"]

        assert results[0]["action"] == "upsert" and results[0]["model"] == "work_item"


@pytest.mark.django_db
class TestScope:
    def test_a_project_feed_holds_that_project_only(self, api_key_client, workspace, project, create_user):
        other = make_project(workspace, create_user, "OT")
        item(project, "Here")
        item(other, "There")

        in_project = start(api_key_client, lambda **q: project_feed(workspace, project, **q))
        in_workspace = start(api_key_client, lambda **q: workspace_feed(workspace, **q))

        assert names(in_project) == ["Here"]
        assert sorted(names(in_workspace)) == ["Here", "There"]

    def test_the_workspace_feed_skips_projects_the_caller_is_not_in(self, api_key_client, workspace, project):
        stranger = User.objects.create(email="owner@plane.so", username="owner_user")
        hidden = make_project(workspace, stranger, "HD")
        item(hidden, "Hidden")
        item(project, "Visible")

        assert names(start(api_key_client, lambda **q: workspace_feed(workspace, **q))) == ["Visible"]

    def test_another_workspaces_items_never_show(self, api_key_client, workspace, project, create_user):
        from plane.db.models import Workspace

        elsewhere = Workspace.objects.create(name="Else", owner=create_user, slug="else")
        WorkspaceMember.objects.create(workspace=elsewhere, member=create_user, role=20)
        item(make_project(elsewhere, create_user, "EL"), "Elsewhere")
        item(project, "Here")

        assert names(start(api_key_client, lambda **q: workspace_feed(workspace, **q))) == ["Here"]

    def test_drafts_and_triage_stay_out(self, api_key_client, workspace, project):
        item(project, "Visible")
        draft = item(project, "Draft")
        Issue.all_objects.filter(pk=draft.pk).update(is_draft=True)
        triage = item(project, "Triaged")
        state = State.triage_objects.get(project=project)
        Issue.all_objects.filter(pk=triage.pk).update(state=state)

        assert names(start(api_key_client, lambda **q: project_feed(workspace, project, **q))) == ["Visible"]

    def test_a_restricted_guest_sees_only_their_own_items(self, workspace, project, create_user):
        guest = User.objects.create(email="guest@plane.so", username="guest_user")
        WorkspaceMember.objects.create(workspace=workspace, member=guest, role=5)
        ProjectMember.objects.create(project=project, member=guest, role=5, is_active=True)
        item(project, "Not theirs")
        mine = item(project, "Theirs")
        Issue.all_objects.filter(pk=mine.pk).update(created_by=guest)
        client = APIClient()
        client.credentials(HTTP_X_API_KEY=APIToken.objects.create(user=guest, label="guest").token)

        assert names(start(client, lambda **q: project_feed(workspace, project, **q))) == ["Theirs"]
        assert names(start(client, lambda **q: workspace_feed(workspace, **q))) == ["Theirs"]

    def test_an_outsider_is_refused(self, workspace, project):
        outsider = User.objects.create(email="out@plane.so", username="out_user")
        client = APIClient()
        client.credentials(HTTP_X_API_KEY=APIToken.objects.create(user=outsider, label="out").token)

        assert client.get(workspace_feed(workspace)).status_code in (403, 404)
        assert client.get(project_feed(workspace, project)).status_code in (403, 404)

    def test_no_credentials_is_refused(self, workspace):
        assert APIClient().get(workspace_feed(workspace)).status_code in (401, 403)


@pytest.mark.django_db
class TestUpdatedAtFilter:
    """PQL's updatedAt compares moments, not days, when the value has a time."""

    def list_names(self, client, workspace, project, pql):
        response = client.get(f"/api/v1/workspaces/{workspace.slug}/projects/{project.id}/work-items/", {"pql": pql})
        assert response.status_code == status.HTTP_200_OK, response.content
        return sorted(row["name"] for row in response.json()["results"])

    def test_a_time_of_day_splits_one_day(self, api_key_client, workspace, project):
        noon = timezone.now().replace(hour=12, minute=0, second=0, microsecond=0)
        item(project, "Morning", noon - datetime.timedelta(minutes=30))
        item(project, "Afternoon", noon + datetime.timedelta(minutes=30))

        after = self.list_names(api_key_client, workspace, project, f'updatedAt > "{noon.isoformat()}"')
        before = self.list_names(api_key_client, workspace, project, f'updatedAt <= "{noon.isoformat()}"')

        assert after == ["Afternoon"]
        assert before == ["Morning"]

    def test_a_bare_date_still_means_the_whole_day(self, api_key_client, workspace, project):
        noon = timezone.now().replace(hour=12, minute=0, second=0, microsecond=0)
        item(project, "Morning", noon - datetime.timedelta(minutes=30))
        item(project, "Afternoon", noon + datetime.timedelta(minutes=30))

        names_on_day = self.list_names(api_key_client, workspace, project, f'updatedAt = "{noon.date().isoformat()}"')

        assert names_on_day == ["Afternoon", "Morning"]
