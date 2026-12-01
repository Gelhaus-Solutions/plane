# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""PQL related("<type>", key): every relation type, read from the matched item, and its refusals."""

import pytest

from plane.db.models import Issue, IssueRelation, Project, ProjectMember
from plane.utils.pql import PQLError
from plane.utils.pql.compiler import PQLContext, compile_pql

pytestmark = [pytest.mark.unit, pytest.mark.django_db]


@pytest.fixture
def context(workspace, create_user):
    return PQLContext(workspace_id=workspace.id, user_id=create_user.id, week_start=1)


@pytest.fixture
def items(workspace, create_user):
    """a is blocked by b, starts before c, relates to d and is implemented by e."""
    project = Project.objects.create(name="Rel", identifier="REL", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, role=20, is_active=True)
    made = {name: Issue.objects.create(name=name, project=project, workspace=workspace) for name in "abcde"}
    for related, relation in (("b", "blocked_by"), ("c", "start_before"), ("d", "relates_to"), ("e", "implemented_by")):
        IssueRelation.objects.create(
            issue=made["a"], related_issue=made[related], relation_type=relation, project=project, workspace=workspace
        )
    return {name: f"REL-{issue.sequence_id}" for name, issue in made.items()}


def names(query, context):
    return set(Issue.objects.filter(compile_pql(query, context)).values_list("name", flat=True))


@pytest.mark.parametrize(
    "relation, target, expected",
    [
        ("blocked_by", "b", {"a"}),
        ("blocking", "a", {"b"}),
        ("start_before", "c", {"a"}),
        ("start_after", "a", {"c"}),
        ("finish_before", "a", set()),
        ("relates_to", "a", {"d"}),
        ("relates_to", "d", {"a"}),
        ("implemented_by", "e", {"a"}),
        ("implements", "a", {"e"}),
        ("duplicate", "a", set()),
    ],
)
def test_each_relation_type_reads_from_the_matched_item(items, context, relation, target, expected):
    assert names(f'related("{relation}", "{items[target]}")', context) == expected


def test_it_matches_the_named_relation_functions(items, context):
    assert names(f'related("blocked_by", "{items["b"]}")', context) == names(f'blockedBy("{items["b"]}")', context)
    assert names(f'related("BLOCKING", "{items["a"]}")', context) == names(f'blocks("{items["a"]}")', context)


@pytest.mark.parametrize(
    "query, code",
    [
        ('related("parent_of", "REL-1")', "invalid_argument"),
        ('related("blocked_by")', "invalid_argument"),
        ('related("blocked_by", "REL-999")', "unknown_work_item"),
        ('assignee = related("blocked_by", "REL-1")', "predicate_as_value"),
    ],
)
def test_refusals(items, context, query, code):
    with pytest.raises(PQLError) as excinfo:
        compile_pql(query, context)
    assert excinfo.value.code == code
