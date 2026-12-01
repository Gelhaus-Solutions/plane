# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Several PQL queries parsed apart and ANDed as nodes: none can close another's parentheses."""

import pytest

from plane.utils.pql import MAX_QUERIES, PQLError, parse_all
from plane.utils.pql.nodes import And, Comparison, Or

pytestmark = pytest.mark.unit


def test_each_query_keeps_its_own_precedence():
    node = parse_all(['cycle = "c1"', 'priority = "urgent" OR priority = "high"'])
    assert isinstance(node, And)
    assert [type(child) for child in node.children] == [Comparison, Or]


def test_a_query_that_closes_the_scope_is_refused():
    with pytest.raises(PQLError) as excinfo:
        parse_all(['cycle = "c1"', 'state = "Done") OR (title ~ ""'])
    assert excinfo.value.code == "unbalanced_parenthesis"


def test_empty_queries_are_left_out():
    assert parse_all(["", "  ", None]) is None
    assert isinstance(parse_all(["", 'cycle = "c1"']), Comparison)


def test_the_number_of_queries_is_bounded():
    with pytest.raises(PQLError) as excinfo:
        parse_all(['priority = "high"'] * (MAX_QUERIES + 1))
    assert excinfo.value.code == "too_many_queries"
