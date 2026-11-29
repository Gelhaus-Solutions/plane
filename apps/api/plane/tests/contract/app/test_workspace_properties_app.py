# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Workspace properties in the web app (D39, D49): the settings page, its editor, the properties box, list columns."""

import json

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import (
    Issue,
    Project,
    ProjectMember,
    State,
    User,
    WorkItemProperty,
    WorkItemPropertyOption,
    WorkItemPropertyValue,
    WorkspaceMember,
)
from plane.utils.properties import set_values


@pytest.fixture
def project(db, workspace, create_user):
    project = Project.objects.create(name="Props", identifier="PRP", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    State.objects.create(name="Todo", project=project, workspace=workspace, group="unstarted", default=True)
    return project


@pytest.fixture
def member_client(db, workspace):
    """A plain workspace member, not an admin, and in no project."""
    user = User.objects.create(email="member@plane.so", username="plain-member", first_name="Plain")
    WorkspaceMember.objects.create(workspace=workspace, member=user, role=15)
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def props_url(workspace, pk=None):
    return f"/api/workspaces/{workspace.slug}/work-item-properties/" + (f"{pk}/" if pk else "")


def values_url(workspace, project, issue, pk=None):
    base = f"/api/workspaces/{workspace.slug}/projects/{project.id}/issues/{issue.id}/properties/"
    return base + (f"{pk}/" if pk else "")


def plain(data):
    """A response's data as the browser gets it, ids as strings."""
    return json.loads(json.dumps(data, default=str))


def severity(session_client, workspace, **extra):
    made = session_client.post(
        props_url(workspace),
        {
            "display_name": "Severity",
            "property_type": "OPTION",
            "shown_as": "list",
            "options": [{"name": "Low"}, {"name": "High", "color": "#E5484D"}],
            **extra,
        },
        format="json",
    )
    assert made.status_code == status.HTTP_201_CREATED, made.data
    return plain(made.data)


@pytest.mark.contract
class TestWorkspacePropertiesApp:
    @pytest.mark.django_db
    def test_admins_make_a_property_with_its_options_and_members_read_it(
        self, session_client, member_client, workspace
    ):
        made = severity(session_client, workspace)
        assert (made["name"], made["shown_as"], made["issue_count"]) == ("severity", "list", 0)
        assert [option["name"] for option in made["options"]] == ["Low", "High"]

        listed = member_client.get(props_url(workspace))
        assert [row["display_name"] for row in listed.data] == ["Severity"]
        refused = member_client.post(props_url(workspace), {"display_name": "Nope", "property_type": "TEXT"})
        assert refused.status_code == status.HTTP_403_FORBIDDEN
        taken = session_client.post(props_url(workspace), {"display_name": "Severity", "property_type": "TEXT"})
        assert taken.status_code == status.HTTP_409_CONFLICT

    @pytest.mark.django_db
    def test_the_editor_renames_reorders_adds_and_drops_options(self, session_client, workspace, project, create_user):
        made = severity(session_client, workspace)
        low, high = made["options"]
        issue = Issue.objects.create(name="Leak", project=project, workspace=workspace, created_by=create_user)
        set_values(issue, WorkItemProperty.objects.get(pk=made["id"]), low["id"])

        edited = session_client.patch(
            props_url(workspace, made["id"]),
            {
                "display_name": "Severity level",
                "shown_as": "detail",
                "options": [{"id": high["id"], "name": "High"}, {"name": "Critical"}],
            },
            format="json",
        )

        assert edited.status_code == status.HTTP_200_OK, edited.data
        assert (edited.data["name"], edited.data["shown_as"]) == ("severity-level", "detail")
        assert [option["name"] for option in edited.data["options"]] == ["High", "Critical"]
        # Low went, and with it the value that named it
        assert not WorkItemPropertyOption.objects.filter(pk=low["id"]).exists()
        assert not WorkItemPropertyValue.objects.filter(issue=issue).exists()

    @pytest.mark.django_db
    def test_the_kind_stays_once_items_carry_values(self, session_client, workspace, project, create_user):
        made = severity(session_client, workspace, is_multi=True)
        prop = WorkItemProperty.objects.get(pk=made["id"])
        issue = Issue.objects.create(name="Leak", project=project, workspace=workspace, created_by=create_user)
        set_values(issue, prop, ["Low", "High"])

        kind = session_client.patch(props_url(workspace, prop.id), {"property_type": "TEXT"}, format="json")
        single = session_client.patch(props_url(workspace, prop.id), {"is_multi": False}, format="json")
        listed = session_client.get(props_url(workspace))

        assert kind.status_code == single.status_code == status.HTTP_400_BAD_REQUEST
        assert listed.data[0]["issue_count"] == 1

    @pytest.mark.django_db
    def test_the_properties_box_reads_and_sets_values(self, session_client, workspace, project, create_user):
        made = severity(session_client, workspace)
        notes = plain(
            session_client.post(
                props_url(workspace), {"display_name": "Browser", "property_type": "TEXT"}, format="json"
            ).data
        )
        issue = Issue.objects.create(name="Leak", project=project, workspace=workspace, created_by=create_user)

        put = session_client.put(values_url(workspace, project, issue, made["id"]), {"value": "High"}, format="json")
        wrong = session_client.put(values_url(workspace, project, issue, made["id"]), {"value": "Meh"}, format="json")
        box = session_client.get(values_url(workspace, project, issue))

        assert (put.status_code, put.data["value"]) == (200, made["options"][1]["id"])
        assert wrong.status_code == status.HTTP_400_BAD_REQUEST
        assert plain(box.data) == {made["id"]: made["options"][1]["id"], notes["id"]: None}

        cleared = session_client.put(values_url(workspace, project, issue, made["id"]), {"value": None}, format="json")
        assert cleared.data["value"] is None

    @pytest.mark.django_db
    def test_list_columns_read_list_properties_on_the_callers_items(
        self, session_client, member_client, workspace, project, create_user
    ):
        made = severity(session_client, workspace)
        hidden = plain(
            session_client.post(
                props_url(workspace), {"display_name": "Browser", "property_type": "TEXT"}, format="json"
            ).data
        )
        issue = Issue.objects.create(name="Leak", project=project, workspace=workspace, created_by=create_user)
        set_values(issue, WorkItemProperty.objects.get(pk=made["id"]), "Low")
        set_values(issue, WorkItemProperty.objects.get(pk=hidden["id"]), "Firefox")
        url = f"/api/workspaces/{workspace.slug}/work-item-property-values/?issues={issue.id},not-an-id"

        mine = session_client.get(url)
        theirs = member_client.get(url)

        assert plain(mine.data) == {str(issue.id): {made["id"]: made["options"][0]["id"]}}
        assert theirs.data == {}
