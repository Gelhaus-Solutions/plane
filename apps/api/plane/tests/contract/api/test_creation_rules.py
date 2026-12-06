# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.
# ruff: noqa: F811

"""Creation rules per work item type and project (E31): what an agent must give and gets by default."""

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import IssueType, Label, Project, ProjectIssueType, ProjectMember
from plane.tests.contract.api.test_mcp import bot, bot_client, tool  # noqa: F401
from plane.utils import bots

pytestmark = pytest.mark.contract


@pytest.fixture
def project(db, workspace, create_user, bot):
    project = Project.objects.create(name="Rules", identifier="RUL", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    bots.add_to_project(bot, project, 15)
    return project


@pytest.fixture
def types(project):
    task = IssueType.objects.create(workspace=project.workspace, name="Task", is_default=True)
    bug = IssueType.objects.create(workspace=project.workspace, name="Bug")
    for issue_type in (task, bug):
        ProjectIssueType.objects.create(project=project, issue_type=issue_type, is_default=issue_type.is_default)
    return {"task": task, "bug": bug}


@pytest.fixture
def items_url(workspace, project):
    return f"/api/v1/workspaces/{workspace.slug}/projects/{project.id}/work-items/"


def rules_url(workspace, project, issue_type):
    return f"/api/v1/workspaces/{workspace.slug}/projects/{project.id}/work-item-types/{issue_type.id}/creation-rules/"


def put_rules(client, workspace, project, issue_type, rules):
    return client.put(rules_url(workspace, project, issue_type), {"creation_rules": rules}, format="json")


def agent_client(bot):
    client = APIClient()
    client.credentials(HTTP_X_API_KEY=bots.issue_token(bot).token)
    return client


class TestRulesEndpoint:
    @pytest.mark.django_db
    def test_rules_are_kept_and_listed_per_type(self, api_key_client, workspace, project, types):
        rules = {"required": ["description_html", "priority"], "defaults": {"priority": "medium"}}
        response = put_rules(api_key_client, workspace, project, types["bug"], rules)
        assert response.status_code == status.HTTP_200_OK, response.content
        assert response.json()["creation_rules"] == rules

        listed = api_key_client.get(f"/api/v1/workspaces/{workspace.slug}/projects/{project.id}/work-item-types/")
        by_name = {row["name"]: row["creation_rules"] for row in listed.json()}
        assert by_name == {"Bug": rules, "Task": {"required": [], "defaults": {}}}

    @pytest.mark.django_db
    def test_a_rule_that_names_nothing_real_is_refused_with_the_field(self, api_key_client, workspace, project, types):
        bug = types["bug"]
        refused = {
            "required": put_rules(api_key_client, workspace, project, bug, {"required": ["mood"]}),
            "default": put_rules(api_key_client, workspace, project, bug, {"defaults": {"parent": "x"}}),
            "label": put_rules(
                api_key_client,
                workspace,
                project,
                bug,
                {"defaults": {"labels": ["0b5b3f0e-5d3b-4f0c-9a50-111111111111"]}},
            ),
            "key": put_rules(api_key_client, workspace, project, bug, {"must": []}),
        }
        assert {name: response.status_code for name, response in refused.items()} == dict.fromkeys(refused, 400)
        assert "required" in refused["required"].json()
        assert "defaults.parent" in refused["default"].json()
        assert "defaults.labels" in refused["label"].json()
        assert "creation_rules" in refused["key"].json()
        assert ProjectIssueType.objects.get(project=project, issue_type=bug).creation_rules == {}

    @pytest.mark.django_db
    def test_an_empty_object_clears_the_rules(self, api_key_client, workspace, project, types):
        put_rules(api_key_client, workspace, project, types["bug"], {"required": ["priority"]})
        response = put_rules(api_key_client, workspace, project, types["bug"], {})
        assert response.status_code == status.HTTP_200_OK
        assert ProjectIssueType.objects.get(project=project, issue_type=types["bug"]).creation_rules == {}

    @pytest.mark.django_db
    def test_a_type_outside_the_project_is_not_found(self, api_key_client, workspace, project, types):
        other = IssueType.objects.create(workspace=workspace, name="Other")
        response = put_rules(api_key_client, workspace, project, other, {"required": ["priority"]})
        assert response.status_code == status.HTTP_404_NOT_FOUND

    @pytest.mark.django_db
    def test_a_project_member_below_admin_may_read_but_not_change_the_rules(
        self,
        workspace,
        project,
        types,
        bot,
        bot_client,
    ):
        client = agent_client(bot)
        assert client.get(rules_url(workspace, project, types["bug"])).status_code == status.HTTP_200_OK
        assert put_rules(client, workspace, project, types["bug"], {}).status_code == status.HTTP_403_FORBIDDEN


class TestCreate:
    @pytest.mark.django_db
    def test_an_agent_that_misses_a_required_field_is_told_which(
        self, api_key_client, workspace, project, types, bot, items_url
    ):
        put_rules(api_key_client, workspace, project, types["bug"], {"required": ["description_html", "labels"]})
        client = agent_client(bot)

        response = client.post(items_url, {"name": "Crash", "type_id": str(types["bug"].id)}, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert response.json() == {
            "description_html": ["description_html is required for Bug work items in this project"],
            "labels": ["labels is required for Bug work items in this project"],
        }

        blank = client.post(
            items_url,
            {"name": "Crash", "type_id": str(types["bug"].id), "description_html": "<p> </p>"},
            format="json",
        )
        assert set(blank.json()) == {"description_html", "labels"}

        label = Label.objects.create(name="crash", project=project, workspace=workspace)
        complete = client.post(
            items_url,
            {
                "name": "Crash",
                "type_id": str(types["bug"].id),
                "description_html": "<p>It dies on start</p>",
                "labels": [str(label.id)],
            },
            format="json",
        )
        assert complete.status_code == status.HTTP_201_CREATED, complete.content

    @pytest.mark.django_db
    def test_a_person_is_not_held_to_the_rules(self, api_key_client, workspace, project, types, items_url):
        put_rules(api_key_client, workspace, project, types["bug"], {"required": ["description_html", "priority"]})
        response = api_key_client.post(items_url, {"name": "Crash", "type_id": str(types["bug"].id)}, format="json")
        assert response.status_code == status.HTTP_201_CREATED, response.content

    @pytest.mark.django_db
    def test_only_the_named_type_is_held(self, api_key_client, workspace, project, types, bot, items_url):
        put_rules(api_key_client, workspace, project, types["bug"], {"required": ["priority"]})
        client = agent_client(bot)
        task = client.post(items_url, {"name": "Chore", "type_id": str(types["task"].id)}, format="json")
        assert task.status_code == status.HTTP_201_CREATED, task.content

    @pytest.mark.django_db
    def test_no_type_means_the_projects_default_type(self, api_key_client, workspace, project, types, bot, items_url):
        put_rules(api_key_client, workspace, project, types["task"], {"required": ["priority"]})
        response = agent_client(bot).post(items_url, {"name": "Chore"}, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert response.json() == {"priority": ["priority is required for Task work items in this project"]}

    @pytest.mark.django_db
    def test_a_default_fills_what_was_left_out_and_meets_its_own_requirement(
        self,
        api_key_client,
        workspace,
        project,
        types,
        bot,
        items_url,
    ):
        label = Label.objects.create(name="agent", project=project, workspace=workspace)
        put_rules(
            api_key_client,
            workspace,
            project,
            types["task"],
            {
                "required": ["priority", "labels"],
                "defaults": {
                    "priority": "high",
                    "labels": [str(label.id)],
                    "description_html": "<p>Filed by an agent</p>",
                },
            },
        )
        client = agent_client(bot)

        response = client.post(items_url, {"name": "Chore"}, format="json")
        assert response.status_code == status.HTTP_201_CREATED, response.content
        item = response.json()
        assert item["priority"] == "high"
        assert item["labels"] == [str(label.id)]
        assert item["description_html"] == "<p>Filed by an agent</p>"

        kept = client.post(items_url, {"name": "Urgent chore", "priority": "urgent"}, format="json")
        assert kept.json()["priority"] == "urgent"

    @pytest.mark.django_db
    def test_a_rule_a_session_token_must_meet_too(self, api_key_client, workspace, project, types, bot, items_url):
        from plane.utils import agent_sessions

        put_rules(api_key_client, workspace, project, types["task"], {"required": ["target_date"]})
        _, session_token, _ = agent_sessions.register(
            bots.issue_token(bot), workspace, {"harness": "claude-code", "external_id": "claude-1"}
        )
        client = APIClient()
        client.credentials(HTTP_X_API_KEY=session_token.token)
        assert client.post(items_url, {"name": "Chore"}, format="json").status_code == status.HTTP_400_BAD_REQUEST
        ok = client.post(items_url, {"name": "Chore", "target_date": "2027-01-15"}, format="json")
        assert ok.status_code == status.HTTP_201_CREATED, ok.content

    @pytest.mark.django_db
    def test_a_project_without_rules_is_unchanged(self, workspace, project, types, bot, items_url):
        response = agent_client(bot).post(items_url, {"name": "Chore"}, format="json")
        assert response.status_code == status.HTTP_201_CREATED, response.content

    @pytest.mark.django_db
    def test_updating_an_item_is_not_a_create(self, api_key_client, workspace, project, types, bot, items_url):
        client = agent_client(bot)
        item = client.post(items_url, {"name": "Chore"}, format="json").json()
        put_rules(api_key_client, workspace, project, types["task"], {"required": ["priority"]})
        response = client.patch(f"{items_url}{item['id']}/", {"name": "Chore renamed"}, format="json")
        assert response.status_code == status.HTTP_200_OK, response.content


class TestMcp:
    @pytest.mark.django_db
    def test_the_mcp_create_names_the_missed_field(self, api_key_client, workspace, project, types, bot_client):
        put_rules(api_key_client, workspace, project, types["task"], {"required": ["description_html"]})
        error, message = tool(bot_client, "workitem", action="create", project_id=str(project.id), name="Chore")
        assert error and "description_html is required for Task work items in this project" in message

        error, item = tool(
            bot_client,
            "workitem",
            action="create",
            project_id=str(project.id),
            name="Chore",
            description_html="<p>Why</p>",
        )
        assert not error, item
