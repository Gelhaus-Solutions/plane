# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Rich filter trees and legacy view filters written out as PQL."""

import datetime

import pytest
from django.utils import timezone

from plane.db.models import Issue, Project, ProjectMember, State
from plane.utils.filters import ComplexFilterBackend, IssueFilterSet
from plane.utils.pql import parse
from plane.utils.pql.compiler import PQLContext, compile_pql
from plane.utils.pql.rich_filters import (
    RichFilterError,
    legacy_filters_to_pql,
    rich_filters_to_pql,
    view_query_to_pql,
)

pytestmark = pytest.mark.unit

ID_A = "11111111-1111-1111-1111-111111111111"
ID_B = "22222222-2222-2222-2222-222222222222"


class TestRichFiltersToPql:
    @pytest.mark.parametrize(
        "tree, expected",
        [
            ({}, ""),
            (None, ""),
            ({"priority": "high"}, 'priority = "high"'),
            ({"priority__exact": "high"}, 'priority = "high"'),
            ({"priority__in": "high,urgent"}, 'priority IN ("high", "urgent")'),
            ({"priority__in": ["high", "urgent"]}, 'priority IN ("high", "urgent")'),
            ({"state_group__in": "started"}, 'stateGroup IN ("started")'),
            ({"state_id": ID_A}, f'state = "{ID_A}"'),
            ({"label_id__in": f"{ID_A},{ID_B}"}, f'label IN ("{ID_A}", "{ID_B}")'),
            ({"assignee_id__in": ID_A}, f'assignee IN ("{ID_A}")'),
            ({"created_by_id": ID_A}, f'createdBy = "{ID_A}"'),
            ({"cycle_id": ID_A}, f'cycle = "{ID_A}"'),
            ({"module_id": ID_A}, f'module = "{ID_A}"'),
            ({"mention_id": ID_A}, f'mention = "{ID_A}"'),
            ({"subscriber_id": ID_A}, f'subscriber = "{ID_A}"'),
            ({"project_id__in": ID_A}, f'project IN ("{ID_A}")'),
            ({"target_date__exact": "2026-10-14"}, 'dueDate = "2026-10-14"'),
            ({"start_date__range": "2026-10-01,2026-10-31"}, 'startDate BETWEEN ("2026-10-01", "2026-10-31")'),
            ({"created_at__exact": "2026-07-30"}, 'createdAt = "2026-07-30"'),
            ({"updated_at__range": ["2026-07-01", "2026-07-30"]}, 'updatedAt BETWEEN ("2026-07-01", "2026-07-30")'),
            ({"is_draft": True}, "isDraft = true"),
            ({"is_archived": "false"}, "isArchived = false"),
        ],
    )
    def test_leaves(self, tree, expected):
        assert rich_filters_to_pql(tree) == expected

    def test_a_leaf_with_several_fields_is_an_and(self):
        assert rich_filters_to_pql({"priority": "high", "state_group": "started"}) == (
            'priority = "high" AND stateGroup = "started"'
        )

    def test_and_or_not(self):
        tree = {
            "and": [
                {"or": [{"priority": "high"}, {"priority": "urgent"}]},
                {"not": {"state_group__in": "completed,cancelled"}},
                {"not": {"and": [{"is_draft": True}, {"label_id": ID_A}]}},
            ]
        }
        text = rich_filters_to_pql(tree)
        assert text == (
            '(priority = "high" OR priority = "urgent") AND NOT stateGroup IN ("completed", "cancelled") '
            f'AND NOT (isDraft = true AND label = "{ID_A}")'
        )
        parse(text)

    def test_empty_values_and_groups_drop_out(self):
        tree = {"and": [{"label_id__in": ""}, {"priority": "high"}, {"or": []}, {"state_id": None}]}
        assert rich_filters_to_pql(tree) == 'priority = "high"'
        assert rich_filters_to_pql({"and": [{"label_id__in": ""}]}) == ""
        assert rich_filters_to_pql({"not": {"label_id__in": ""}}) == ""

    def test_values_are_escaped(self):
        assert rich_filters_to_pql({"priority": 'a"b\\c'}) == 'priority = "a\\"b\\\\c"'
        parse(rich_filters_to_pql({"priority": 'a"b\\c'}))

    @pytest.mark.parametrize(
        "tree",
        [
            {"sequence_id": 4},
            {"priority__gte": "high"},
            {"and": {"priority": "high"}},
            {"and": [{"priority": "high"}], "or": [{"priority": "low"}]},
            {"start_date__range": "2026-10-01"},
            {"priority__range": "a,b"},
            {"is_draft__in": "true"},
            {"is_draft": "maybe"},
            ["priority"],
        ],
    )
    def test_what_has_no_pql_form_is_refused(self, tree):
        with pytest.raises(RichFilterError):
            rich_filters_to_pql(tree)

    def test_every_output_parses(self):
        tree = {
            "and": [
                {"priority__in": "urgent,high"},
                {"or": [{"assignee_id": ID_A}, {"created_by_id": ID_B}]},
                {"target_date__range": "2026-01-01,2026-12-31"},
                {"not": {"or": [{"is_archived": True}, {"state_group": "cancelled"}]}},
            ]
        }
        assert parse(rich_filters_to_pql(tree)) is not None


class TestLegacyFiltersToPql:
    def test_flat_filters_go_through_the_converter(self):
        filters = {"priority": ["high", "urgent"], "state_group": ["started"], "labels": [ID_A]}
        assert legacy_filters_to_pql(filters) == (
            f'priority IN ("high", "urgent") AND stateGroup IN ("started") AND label IN ("{ID_A}")'
        )

    def test_one_filter_is_one_condition(self):
        assert legacy_filters_to_pql({"assignees": [ID_A]}) == f'assignee IN ("{ID_A}")'

    def test_invalid_ids_and_unknown_keys_are_left_out(self):
        assert legacy_filters_to_pql({"state": ["not-an-id"], "bogus": ["x"], "priority": ["low"]}) == (
            'priority IN ("low")'
        )

    def test_empty_is_empty(self):
        assert legacy_filters_to_pql({}) == ""
        assert legacy_filters_to_pql(None) == ""
        assert legacy_filters_to_pql({"priority": [], "labels": None}) == ""

    def test_dates(self):
        filters = {"start_date": ["2026-10-01;after", "2026-10-31;before"], "target_date": ["2026-11-01"]}
        assert legacy_filters_to_pql(filters) == (
            'startDate >= "2026-10-01" AND startDate <= "2026-10-31" AND dueDate = "2026-11-01"'
        )

    def test_relative_dates_keep_their_meaning(self):
        filters = {
            "target_date": ["2_weeks;after;fromnow"],
            "start_date": ["1_months;before;fromnow"],
            "created_at": ["3_weeks;after;ago"],
        }
        assert legacy_filters_to_pql(filters) == (
            "startDate <= daysFromNow(30) AND dueDate >= daysFromNow(14) AND createdAt >= daysAgo(21)"
        )

    def test_dates_the_converter_never_carried(self):
        assert legacy_filters_to_pql({"updated_at": ["2026-01-01;after"], "completed_at": ["2026-02-01;before"]}) == (
            'updatedAt >= "2026-01-01" AND completedAt <= "2026-02-01"'
        )

    def test_a_relative_date_without_a_direction_is_skipped(self):
        assert legacy_filters_to_pql({"target_date": ["2_weeks;after"]}) == ""

    def test_a_bad_date_is_refused(self):
        with pytest.raises(RichFilterError):
            legacy_filters_to_pql({"target_date": ["soon;after"]})

    def test_everything_parses(self):
        filters = {
            "priority": ["high"],
            "assignees": [ID_A],
            "target_date": ["1_weeks;before;fromnow", "2026-01-01;after"],
        }
        assert parse(legacy_filters_to_pql(filters)) is not None


class TestViewQuery:
    def test_chips_win_over_old_filters(self):
        assert view_query_to_pql({"priority": "low"}, {"priority": ["high"]}) == 'priority = "low"'

    def test_old_filters_when_there_are_no_chips(self):
        assert view_query_to_pql({}, {"priority": ["high"]}) == 'priority IN ("high")'

    def test_neither(self):
        assert view_query_to_pql({}, {}) == ""


@pytest.mark.django_db
class TestSameItemsAsTheTree:
    """The PQL of a tree returns the items the tree itself returns."""

    @pytest.fixture
    def items(self, workspace, create_user):
        project = Project.objects.create(name="Rich", identifier="RCH", workspace=workspace, created_by=create_user)
        ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
        started = State.objects.create(name="Doing", group="started", project=project, workspace=workspace)
        backlog = State.objects.create(name="Later", group="backlog", project=project, workspace=workspace)
        today = timezone.localdate()
        specs = [
            ("a", "high", started, today),
            ("b", "urgent", backlog, today + datetime.timedelta(days=3)),
            ("c", "low", started, None),
            ("d", "high", backlog, today - datetime.timedelta(days=9)),
        ]
        for name, priority, state, due in specs:
            Issue.objects.create(
                name=name, priority=priority, state=state, target_date=due, project=project, workspace=workspace
            )
        return project

    def by_tree(self, tree):
        class View:
            filterset_class = IssueFilterSet

        queryset = ComplexFilterBackend()._apply_json_filter(Issue.objects.all(), tree, View())
        return set(queryset.values_list("name", flat=True))

    def by_pql(self, tree, workspace, create_user):
        context = PQLContext(workspace_id=workspace.id, user_id=create_user.id)
        return set(Issue.objects.filter(compile_pql(rich_filters_to_pql(tree), context)).values_list("name", flat=True))

    @pytest.mark.parametrize(
        "tree",
        [
            {"priority__in": "high,urgent"},
            {"state_group": "started"},
            {"and": [{"priority": "high"}, {"state_group__in": "backlog"}]},
            {"or": [{"priority": "low"}, {"state_group": "backlog"}]},
            {"not": {"priority__in": "high,low"}},
            {"and": [{"not": {"state_group": "started"}}, {"priority__in": "high,urgent"}]},
        ],
    )
    def test_same_items(self, tree, items, workspace, create_user):
        assert self.by_pql(tree, workspace, create_user) == self.by_tree(tree)
        assert self.by_tree(tree)

    def test_a_date_range(self, items, workspace, create_user):
        today = timezone.localdate()
        tree = {"target_date__range": f"{today},{today + datetime.timedelta(days=5)}"}
        assert self.by_pql(tree, workspace, create_user) == self.by_tree(tree) == {"a", "b"}

    def test_a_relative_legacy_date(self, items, workspace, create_user):
        context = PQLContext(workspace_id=workspace.id, user_id=create_user.id)
        text = legacy_filters_to_pql({"target_date": ["1_weeks;after;ago", "1_weeks;before;fromnow"]})
        names = set(Issue.objects.filter(compile_pql(text, context)).values_list("name", flat=True))
        assert names == {"a", "b"}
