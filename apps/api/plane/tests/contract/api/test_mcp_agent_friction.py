# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""What three weeks of session logs showed agents tripping over (PLANE-299): argument names they guess, work
items and projects named by key, PQL mistakes, filing the same item twice, one call per item, new projects."""

from datetime import timedelta

import pytest
from django.utils import timezone

from plane.db.models import Issue, IssueComment, Label, Module, Project, ProjectMember, State
from plane.mcp.tools import corrected_pql
from plane.tests.contract.api.test_mcp import bot, bot_client, project, tool  # noqa: F401


def make_item(bot_client, project, name="Wire /mcp", **extra):  # noqa: F811
    error, item = tool(bot_client, "workitem", action="create", project_id=str(project.id), name=name, **extra)
    assert not error, item
    return item


@pytest.mark.contract
class TestNames:
    @pytest.mark.django_db
    def test_guessed_argument_names_mean_the_real_ones(self, bot_client, project):  # noqa: F811
        make_item(bot_client, project)
        error, item = tool(bot_client, "workitem", action="retrieve_by_identifier", identifier="AGT-1")
        assert not error and item["name"] == "Wire /mcp"
        error, item = tool(bot_client, "workitem", action="retrieve_by_identifier", issue_identifier="agt-1")
        assert not error and item["name"] == "Wire /mcp"
        error, listed = tool(bot_client, "workitem", action="list", project_identifier="AGT", limit=5)
        assert not error and len(listed["results"]) == 1
        error, message = tool(bot_client, "workitem", action="list", colour="red")
        assert error and "Unknown argument(s) for workitem: colour" in message

    @pytest.mark.django_db
    def test_a_key_stands_for_the_work_item_and_its_project(self, bot_client, project):  # noqa: F811
        item = make_item(bot_client, project)
        error, comment = tool(
            bot_client, "workitem_comment", action="create", workitem_identifier="AGT-1", comment_html="<p>On it.</p>"
        )
        assert not error, comment
        assert str(IssueComment.objects.get(pk=comment["id"]).issue_id) == item["id"]
        error, updated = tool(bot_client, "workitem", action="update", workitem_id="agt-1", priority="urgent")
        assert not error and updated["priority"] == "urgent"
        error, child = tool(bot_client, "workitem", action="create", project_id="agt", name="Child", parent="AGT-1")
        assert not error and str(child["parent"]) == item["id"]

    @pytest.mark.django_db
    def test_an_unknown_key_or_project_says_so(self, bot_client, project):  # noqa: F811
        error, message = tool(bot_client, "workitem", action="update", workitem_id="AGT-99", name="x")
        assert error and message.startswith("Plane answered 404")
        error, message = tool(bot_client, "workitem", action="list", project_id="NOPE")
        assert error and "No project with the identifier or name 'NOPE'" in message

    @pytest.mark.django_db
    def test_members_labels_cycles_and_modules_by_name(self, bot_client, project, create_user):  # noqa: F811
        Project.objects.filter(pk=project.pk).update(cycle_view=True, module_view=True)
        bug = Label.objects.create(project=project, name="Bug", color="#f00")
        here = {"project_id": str(project.id)}

        item = make_item(bot_client, project, assignees=["test@plane.so"], labels=["bug"])
        assert item["assignees"] == [str(create_user.id)] and item["labels"] == [str(bug.id)]
        error, updated = tool(
            bot_client, "workitem", action="manage_assignee", workitem_id="AGT-1", remove_user_id="Test User"
        )
        assert not error and updated["assignees"] == []
        error, updated = tool(bot_client, "workitem", action="manage_label", workitem_id="AGT-1", add_label_id="BUG")
        assert not error and updated["labels"] == [str(bug.id)]

        today = timezone.now().date()
        error, cycle = tool(
            bot_client,
            "cycle",
            action="create",
            name="Sprint 1",
            start_date=str(today - timedelta(days=1)),
            end_date=str(today + timedelta(days=7)),
            **here,
        )
        assert not error, cycle
        error, managed = tool(
            bot_client, "cycle", action="manage_workitems", cycle_id="sprint 1", add_ids="AGT-1", **here
        )
        assert not error and managed == {"added": [item["id"]], "removed": []}
        error, inside = tool(bot_client, "cycle", action="list_workitems", cycle_id="Sprint 1", **here)
        assert not error and [r["id"] for r in inside["results"]] == [item["id"]]

        error, module = tool(
            bot_client, "module", action="create", name="Search", lead="Test User", members="test@plane.so", **here
        )
        assert not error and Module.objects.get(pk=module["id"]).lead_id == create_user.id
        error, managed = tool(
            bot_client, "module", action="manage_workitems", module_id="search", add_ids="agt-1", **here
        )
        assert not error and managed == {"added": [item["id"]], "removed": []}

    @pytest.mark.django_db
    def test_a_name_that_matches_nothing_says_what_there_is(self, bot_client, project):  # noqa: F811
        Project.objects.filter(pk=project.pk).update(cycle_view=True)
        Label.objects.create(project=project, name="Bug", color="#f00")
        here = {"project_id": str(project.id)}
        error, message = tool(bot_client, "workitem", action="create", name="x", assignees=["Nobody"], **here)
        assert error and "No member named 'Nobody'" in message
        error, message = tool(bot_client, "workitem", action="create", name="x", labels=["feature"], **here)
        assert error and "No label named 'feature' in this project; its labels: Bug" in message
        error, message = tool(bot_client, "cycle", action="retrieve", cycle_id="Sprint 9", **here)
        assert error and "No cycle named 'Sprint 9' in this project; its cycles: none" in message
        error, message = tool(
            bot_client, "cycle", action="manage_workitems", cycle_id=str(project.id), add_ids="x", **here
        )
        assert error and "'x' is neither a work item id nor a key" in message
        assert not Issue.objects.filter(project=project).exists()


@pytest.mark.contract
class TestPql:
    def test_bare_values_are_quoted(self):
        error = {"code": "unquoted_value", "position": 11}
        assert corrected_pql("priority = urgent AND title ~ mcp", error) == 'priority = "urgent" AND title ~ "mcp"'

    def test_unknown_fields_take_the_nearest_name(self):
        assert corrected_pql('name ~ "x"', {"code": "unknown_field", "position": 0}) == 'title ~ "x"'
        assert corrected_pql('priorty = "high"', {"code": "unknown_field", "position": 0}) == 'priority = "high"'
        assert corrected_pql('zzz = "high"', {"code": "unknown_field", "position": 0}) is None

    @pytest.mark.django_db
    def test_a_pql_error_comes_back_with_the_corrected_query(self, bot_client, project):  # noqa: F811
        error, message = tool(bot_client, "workitem", action="list", project_id=str(project.id), pql="priority = high")
        assert error and message.startswith("PQL error: ")
        assert 'Corrected query: priority = "high"' in message


@pytest.mark.contract
class TestOnceAndBatches:
    @pytest.mark.django_db
    def test_filing_the_same_item_twice_returns_the_first(self, bot_client, project):  # noqa: F811
        first = make_item(bot_client, project, external_source="digest", external_id="s1-a")
        again = make_item(bot_client, project, name="Wire /mcp again", external_source="digest", external_id="s1-a")
        assert again["existing"] is True and again["id"] == first["id"]
        assert Issue.objects.filter(project=project).count() == 1

    @pytest.mark.django_db
    def test_batch_create_and_update_answer_per_item(self, bot_client, project):  # noqa: F811
        error, made = tool(
            bot_client,
            "workitem",
            action="batch_create",
            project_id="AGT",
            priority="low",
            items=[
                {"name": "One", "external_source": "import", "external_id": "1"},
                {"name": "Two", "priority": "high"},
                {"priority": "high"},
                {"name": "One again", "external_source": "import", "external_id": "1"},
            ],
        )
        assert not error, made
        assert (made["done"], made["failed"]) == (3, 1)
        rows = made["results"]
        assert "needs: name" in rows[2]["error"] and rows[3]["existing"] is True and rows[3]["id"] == rows[0]["id"]
        assert Issue.objects.get(pk=rows[0]["id"]).priority == "low"
        assert Issue.objects.get(pk=rows[1]["id"]).priority == "high"

        error, moved = tool(
            bot_client,
            "workitem",
            action="batch_update",
            items=[{"workitem_id": "AGT-1", "priority": "urgent"}, {"workitem_id": "AGT-2", "name": "Two, renamed"}],
        )
        assert not error and moved["done"] == 2, moved
        assert Issue.objects.get(pk=rows[0]["id"]).priority == "urgent"

        error, said = tool(
            bot_client,
            "workitem_comment",
            action="batch_create",
            items=[
                {"workitem_id": "AGT-1", "comment_html": "<p>a</p>", "external_source": "x", "external_id": "c1"},
                {"workitem_id": "AGT-1", "comment_html": "<p>a</p>", "external_source": "x", "external_id": "c1"},
            ],
        )
        assert not error and said["done"] == 2 and said["results"][1]["existing"] is True, said
        assert IssueComment.objects.filter(issue_id=rows[0]["id"]).count() == 1

    @pytest.mark.django_db
    def test_a_batch_has_bounds(self, bot_client, project):  # noqa: F811
        error, message = tool(bot_client, "workitem", action="batch_create", items=[])
        assert error and "needs: items" in message
        error, message = tool(
            bot_client,
            "workitem",
            action="batch_create",
            project_id="AGT",
            items=[{"name": str(i)} for i in range(101)],
        )
        assert error and "At most 100" in message


@pytest.mark.contract
class TestProvision:
    @pytest.mark.django_db
    def test_a_project_from_a_template_and_again(self, bot_client, bot, project, workspace, create_user):  # noqa: F811
        project.module_view = True
        project.epic_view = True
        project.save()
        kind = Label.objects.create(project=project, workspace=workspace, name="kind", color="#111111")
        Label.objects.create(project=project, workspace=workspace, name="bug", color="#ff0000", parent=kind)

        error, done = tool(
            bot_client, "project", action="provision", identifier="new", name="New area", template_project_id="AGT"
        )
        assert not error, done
        made = Project.objects.get(workspace=workspace, identifier="NEW")
        assert done["created"] is True and done["project"]["id"] == str(made.id)
        assert made.module_view and made.epic_view
        labels = {label.name: label for label in Label.objects.filter(project=made)}
        assert set(labels) == {"kind", "bug"} and labels["bug"].parent_id == labels["kind"].id
        member = ProjectMember.objects.get(project=made, member=create_user)
        assert member.role == 20 and ProjectMember.objects.filter(project=made, member=bot.user).exists()
        assert State.objects.filter(project=made, name="Review").exists()

        error, again = tool(bot_client, "project", action="provision", identifier="NEW", template_project_id="AGT")
        assert not error and again["created"] is False
        assert (again["labels_added"], again["members_added"], again["features"]) == ([], [], [])

    @pytest.mark.django_db
    def test_a_new_project_needs_a_name(self, bot_client, project):  # noqa: F811
        error, message = tool(bot_client, "project", action="provision", identifier="OTHER")
        assert error and "needs a name" in message
