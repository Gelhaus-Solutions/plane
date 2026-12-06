# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.
# ruff: noqa: F811

"""Idempotency-Key on the cycle, module, link and bulk creates (E31): a retry gets the first answer."""

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework import status

from plane.db.models import Cycle, CycleIssue, IdempotencyKey, Issue, IssueLink, Module, ModuleIssue, Project, State
from plane.tests.contract.api.test_idempotency import project, send  # noqa: F401
from plane.utils.state_groups import default_states
from plane.tests.contract.api.test_mcp import bot, bot_client, tool  # noqa: F401

pytestmark = pytest.mark.contract

OPEN = "stateGroup IN openStates()"


@pytest.fixture(autouse=True)
def features_on(project):
    Project.objects.filter(pk=project.pk).update(cycle_view=True, module_view=True)
    State.objects.bulk_create(default_states(project))


@pytest.fixture
def base(workspace, project):
    return f"/api/v1/workspaces/{workspace.slug}/projects/{project.id}/"


class TestCycles:
    @pytest.mark.django_db
    def test_a_retried_create_makes_one_cycle(self, api_key_client, project, base):
        body = {"name": "Sprint 1"}
        first = send(api_key_client, base + "cycles/", body, "cycle-1")
        again = send(api_key_client, base + "cycles/", body, "cycle-1")

        assert first.status_code == again.status_code == status.HTTP_201_CREATED
        assert again.json() == first.json()
        assert again["Idempotent-Replayed"] == "true"
        assert Cycle.objects.filter(project=project).count() == 1

    @pytest.mark.django_db
    def test_a_key_used_for_another_cycle_is_refused(self, api_key_client, project, base):
        send(api_key_client, base + "cycles/", {"name": "Sprint 1"}, "cycle-1")
        other = send(api_key_client, base + "cycles/", {"name": "Sprint 2"}, "cycle-1")

        assert other.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        assert other.json()["code"] == "idempotency_key_reused"
        assert Cycle.objects.filter(project=project).count() == 1

    @pytest.mark.django_db
    def test_a_refused_cycle_can_be_corrected_under_the_same_key(self, api_key_client, project, base):
        refused = send(api_key_client, base + "cycles/", {"name": "Half", "start_date": "2026-01-01"}, "cycle-1")
        assert refused.status_code == status.HTTP_400_BAD_REQUEST
        assert not IdempotencyKey.objects.exists()

        fixed = send(api_key_client, base + "cycles/", {"name": "Whole"}, "cycle-1")
        assert fixed.status_code == status.HTTP_201_CREATED

    @pytest.mark.django_db
    def test_adding_work_items_twice_under_one_key_is_answered_once(self, api_key_client, project, base, create_user):
        cycle = Cycle.objects.create(name="Open", project=project, owned_by=create_user)
        issue = Issue.objects.create(name="Plan it", project=project)
        body = {"issues": [str(issue.id)]}
        url = base + f"cycles/{cycle.id}/cycle-issues/"

        first = send(api_key_client, url, body, "add-1")
        again = send(api_key_client, url, body, "add-1")

        assert first.status_code == again.status_code == status.HTTP_200_OK
        assert again.json() == first.json()
        assert again["Idempotent-Replayed"] == "true"
        assert CycleIssue.objects.filter(cycle=cycle).count() == 1


class TestModules:
    @pytest.mark.django_db
    def test_a_retried_create_makes_one_module(self, api_key_client, project, base):
        body = {"name": "Billing"}
        first = send(api_key_client, base + "modules/", body, "module-1")
        again = send(api_key_client, base + "modules/", body, "module-1")

        assert first.status_code == again.status_code == status.HTTP_201_CREATED
        assert again.json() == first.json()
        assert again["Idempotent-Replayed"] == "true"
        assert Module.objects.filter(project=project).count() == 1

    @pytest.mark.django_db
    def test_a_key_used_for_another_module_is_refused(self, api_key_client, project, base):
        send(api_key_client, base + "modules/", {"name": "Billing"}, "module-1")
        other = send(api_key_client, base + "modules/", {"name": "Search"}, "module-1")

        assert other.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        assert Module.objects.filter(project=project).count() == 1

    @pytest.mark.django_db
    def test_adding_work_items_twice_under_one_key_is_answered_once(self, api_key_client, project, base):
        module = Module.objects.create(name="Billing", project=project)
        issue = Issue.objects.create(name="Invoice", project=project)
        body = {"issues": [str(issue.id)]}
        url = base + f"modules/{module.id}/module-issues/"

        first = send(api_key_client, url, body, "add-1")
        again = send(api_key_client, url, body, "add-1")

        assert first.status_code == again.status_code == status.HTTP_200_OK
        assert again.json() == first.json()
        assert again["Idempotent-Replayed"] == "true"
        assert ModuleIssue.objects.filter(module=module).count() == 1


class TestLinks:
    @pytest.mark.django_db
    def test_a_retried_link_is_made_once(self, api_key_client, project, base):
        issue = Issue.objects.create(name="Spec", project=project)
        url = base + f"work-items/{issue.id}/links/"
        body = {"url": "https://example.com/spec", "title": "Spec"}

        first = send(api_key_client, url, body, "link-1")
        again = send(api_key_client, url, body, "link-1")

        assert first.status_code == again.status_code == status.HTTP_201_CREATED
        assert again.json() == first.json()
        assert again["Idempotent-Replayed"] == "true"
        assert IssueLink.objects.filter(issue=issue).count() == 1

    @pytest.mark.django_db
    def test_the_same_key_on_another_work_item_is_refused(self, api_key_client, project, base):
        one = Issue.objects.create(name="One", project=project)
        two = Issue.objects.create(name="Two", project=project)
        body = {"url": "https://example.com/spec"}
        send(api_key_client, base + f"work-items/{one.id}/links/", body, "link-1")

        other = send(api_key_client, base + f"work-items/{two.id}/links/", body, "link-1")

        assert other.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        assert not IssueLink.objects.filter(issue=two).exists()


class TestBulk:
    @pytest.mark.django_db
    def test_a_retried_bulk_change_is_answered_once(self, api_key_client, project, base):
        Issue.objects.create(name="One", project=project)
        body = {"pql": OPEN, "set": {"priority": "high"}, "dry_run": False}

        first = send(api_key_client, base + "work-items/bulk/", body, "bulk-1")
        again = send(api_key_client, base + "work-items/bulk/", body, "bulk-1")

        assert first.status_code == again.status_code == status.HTTP_200_OK
        assert first.json()["done"] == 1
        assert again.json() == first.json()
        assert again["Idempotent-Replayed"] == "true"

    @pytest.mark.django_db
    def test_a_dry_run_key_cannot_be_reused_for_the_real_change(self, api_key_client, project, base):
        Issue.objects.create(name="One", project=project)
        change = {"pql": OPEN, "set": {"priority": "high"}}
        send(api_key_client, base + "work-items/bulk/", change, "bulk-1")

        real = send(api_key_client, base + "work-items/bulk/", {**change, "dry_run": False}, "bulk-1")

        assert real.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        assert Issue.objects.get(project=project).priority != "high"


class TestExpiry:
    @pytest.mark.django_db
    def test_a_cycle_key_past_its_day_is_forgotten(self, api_key_client, project, base):
        send(api_key_client, base + "cycles/", {"name": "Old"}, "old")
        IdempotencyKey.objects.update(created_at=timezone.now() - timedelta(hours=25))

        again = send(api_key_client, base + "cycles/", {"name": "New"}, "old")

        assert again.status_code == status.HTTP_201_CREATED
        assert Cycle.objects.filter(project=project).count() == 2


class TestMcp:
    @pytest.mark.django_db
    def test_a_retried_cycle_create_is_marked_existing(self, bot_client, project):
        args = {"action": "create", "project_id": str(project.id), "name": "Sprint", "idempotency_key": "c-1"}
        error, first = tool(bot_client, "cycle", **args)
        again_error, again = tool(bot_client, "cycle", **args)

        assert not error and not again_error
        assert again["id"] == first["id"] and again["existing"] is True
        assert "existing" not in first
        assert Cycle.objects.filter(project=project).count() == 1

    @pytest.mark.django_db
    def test_a_retried_module_create_is_marked_existing(self, bot_client, project):
        args = {"action": "create", "project_id": str(project.id), "name": "Billing", "idempotency_key": "m-1"}
        tool(bot_client, "module", **args)
        error, again = tool(bot_client, "module", **args)

        assert not error and again["existing"] is True
        assert Module.objects.filter(project=project).count() == 1

    @pytest.mark.django_db
    def test_a_retried_link_create_is_marked_existing(self, bot_client, project):
        issue = Issue.objects.create(name="Spec", project=project)
        args = {
            "action": "create",
            "project_id": str(project.id),
            "workitem_id": str(issue.id),
            "url": "https://example.com/spec",
            "idempotency_key": "l-1",
        }
        tool(bot_client, "workitem_link", **args)
        error, again = tool(bot_client, "workitem_link", **args)

        assert not error and again["existing"] is True
        assert IssueLink.objects.filter(issue=issue).count() == 1

    @pytest.mark.django_db
    def test_a_retried_bulk_change_is_marked_existing(self, bot_client, project):
        Issue.objects.create(name="One", project=project)
        args = {
            "project_id": str(project.id),
            "pql": OPEN,
            "set": {"priority": "high"},
            "dry_run": False,
            "idempotency_key": "b-1",
        }
        tool(bot_client, "workitem_bulk", **args)
        error, again = tool(bot_client, "workitem_bulk", **args)

        assert not error and again["existing"] is True and again["done"] == 1

    @pytest.mark.django_db
    def test_a_retried_add_to_a_cycle_goes_through_with_the_key(self, bot_client, project, create_user):
        cycle = Cycle.objects.create(name="Open", project=project, owned_by=create_user)
        issue = Issue.objects.create(name="Plan it", project=project)
        args = {
            "action": "manage_workitems",
            "project_id": str(project.id),
            "cycle_id": str(cycle.id),
            "add_ids": str(issue.id),
            "idempotency_key": "a-1",
        }
        tool(bot_client, "cycle", **args)
        error, again = tool(bot_client, "cycle", **args)

        assert not error and again["added"] == [str(issue.id)]
        assert IdempotencyKey.objects.filter(key="a-1").count() == 1
        assert CycleIssue.objects.filter(cycle=cycle).count() == 1
