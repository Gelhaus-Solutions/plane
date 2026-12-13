# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from rest_framework import filters
from rest_framework.exceptions import ValidationError

from .compiler import PQLContext, compile_node, compile_pql
from .errors import PQLError
from .parser import parse_all


class PQLQueryError(ValidationError):
    """A 400 whose body keeps the error's position as a number, for editors to point at."""

    def __init__(self, error):
        super().__init__(error.message, code=error.code)
        self.detail = {"pql": error.as_dict()}


def apply_pql(queryset, text, context):
    """Filter a work item queryset by a PQL query, or by a list of them: each is parsed on its own and they combine
    with AND. A bad query raises a 400 with its position."""
    try:
        if isinstance(text, str):
            q = compile_pql(text, context)
        else:
            node = parse_all(text)
            q = None if node is None else compile_node(node, context)
    except PQLError as error:
        raise PQLQueryError(error)
    return queryset if q is None else queryset.filter(q)


def pql_params(request):
    """Every ``pql`` the request gives, in order; a list wants them all, ANDed."""
    return [text for text in request.GET.getlist("pql") if text.strip()]


class PQLFilterBackend(filters.BaseFilterBackend):
    """Applies the ``pql`` query parameter to work item list endpoints.

    Sits next to ComplexFilterBackend: both may be given, and they combine with AND.
    """

    query_param = "pql"

    def filter_queryset(self, request, queryset, view):
        text = request.query_params.get(self.query_param)
        if not text or not text.strip():
            return queryset
        context = PQLContext.for_request(request, view.kwargs.get("slug"))
        return apply_pql(queryset, text, context)
