# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Rich filter trees and legacy view filters as PQL text.

A saved view's query is PQL. A view saved with chips (a rich filter tree, the shape ``ComplexFilterBackend`` reads) or
with the old flat ``filters`` is written out as PQL through here:

- ``rich_filters_to_pql`` turns a tree such as
  ``{"and": [{"priority__in": "high,urgent"}, {"state_group": "started"}]}`` into
  ``priority IN ("high", "urgent") AND stateGroup = "started"``.
- ``legacy_filters_to_pql`` goes from the old flat ``filters`` dict through ``LegacyToRichFiltersConverter``. Dates
  that converter leaves out (relative ones such as ``2_weeks;after;fromnow``, and ``created_at`` and the like) are
  written here with the same meaning as ``plane.utils.issue_filters``.
"""

import re
from datetime import date

from plane.utils.filters import LegacyToRichFiltersConverter

LOGICAL = ("and", "or", "not")

# Rich filter field -> PQL field, with the kind of value it takes
FIELDS = {
    "assignee_id": ("assignee", "id"),
    "cycle_id": ("cycle", "id"),
    "module_id": ("module", "id"),
    "mention_id": ("mention", "id"),
    "label_id": ("label", "id"),
    "subscriber_id": ("subscriber", "id"),
    "created_by_id": ("createdBy", "id"),
    "state_id": ("state", "id"),
    "project_id": ("project", "id"),
    "state_group": ("stateGroup", "text"),
    "priority": ("priority", "text"),
    "start_date": ("startDate", "date"),
    "target_date": ("dueDate", "date"),
    "created_at": ("createdAt", "date"),
    "updated_at": ("updatedAt", "date"),
    "is_draft": ("isDraft", "boolean"),
    "is_archived": ("isArchived", "boolean"),
}

# Legacy flat keys for the dates the converter does not carry whole
LEGACY_DATES = {
    "start_date": "startDate",
    "target_date": "dueDate",
    "created_at": "createdAt",
    "updated_at": "updatedAt",
    "completed_at": "completedAt",
}

_RELATIVE = re.compile(r"^(\d+)_(weeks|months)$")


class RichFilterError(ValueError):
    """A filter tree or legacy filter that has no PQL form."""


def quote(value):
    escaped = str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t")
    return f'"{escaped}"'


def _items(value):
    if isinstance(value, (list, tuple)):
        items = value
    elif isinstance(value, str):
        items = value.split(",")
    else:
        items = [value]
    return [str(item).strip() for item in items if item is not None and str(item).strip() not in ("", "null")]


def _boolean(value):
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in ("true", "1"):
        return True
    if text in ("false", "0"):
        return False
    raise RichFilterError(f"Not a boolean: {value!r}")


def _split(key):
    """``state_id__in`` -> (``state_id``, ``in``); no suffix means ``exact``."""
    for operator in ("in", "range", "exact"):
        suffix = f"__{operator}"
        if key.endswith(suffix) and key[: -len(suffix)] in FIELDS:
            return key[: -len(suffix)], operator
    return key, "exact"


def _leaf(key, value):
    """One ``field__operator: value`` as PQL, or ``None`` when it has no value to filter by."""
    field, operator = _split(key)
    if field not in FIELDS:
        raise RichFilterError(f"Unsupported filter field: {key}")
    name, kind = FIELDS[field]
    if kind == "boolean":
        if operator != "exact":
            raise RichFilterError(f"{key} takes true or false")
        return None if value is None or value == "" else f"{name} = {'true' if _boolean(value) else 'false'}"
    items = _items(value)
    if not items:
        return None
    if operator == "range":
        if kind != "date" or len(items) != 2:
            raise RichFilterError(f"{key} takes two dates")
        return f"{name} BETWEEN ({quote(items[0])}, {quote(items[1])})"
    if operator == "in" or len(items) > 1:
        return f"{name} IN ({', '.join(quote(item) for item in items)})"
    return f"{name} = {quote(items[0])}"


def _node(node):
    """(text, compound) for a tree node; text is ``None`` when nothing in it filters."""
    if not isinstance(node, dict):
        raise RichFilterError("A filter is an object")
    logical = [key for key in node if key.lower() in LOGICAL]
    if logical:
        if len(node) != 1:
            raise RichFilterError("and, or and not stand alone in their object")
        key = logical[0].lower()
        children = node[logical[0]]
        if key == "not":
            text, compound = _node(children)
            if text is None:
                return None, False
            return (f"NOT ({text})" if compound else f"NOT {text}"), False
        if not isinstance(children, list):
            raise RichFilterError(f"{key} takes a list")
        return _join(key.upper(), [_node(child) for child in children])
    return _join("AND", [(_leaf(key, value), False) for key, value in node.items()])


def _join(word, parts):
    texts = [(text, compound) for text, compound in parts if text is not None]
    if not texts:
        return None, False
    if len(texts) == 1:
        return texts[0]
    wrapped = [f"({text})" if compound else text for text, compound in texts]
    return f" {word} ".join(wrapped), True


def rich_filters_to_pql(tree):
    """The PQL a rich filter tree stands for; an empty tree, and one that filters on nothing, give ``""``."""
    if not tree:
        return ""
    text, _ = _node(tree)
    return text or ""


def _relative_moment(value, direction):
    """``2_weeks;after;fromnow`` -> ``weeksFromNow(2)``; months count 30 days, as issue_filters does."""
    amount, term = value.split("_")
    days = int(amount) * (7 if term == "weeks" else 30)
    return f"daysFromNow({days})" if direction == "fromnow" else f"daysAgo({days})"


def _legacy_date(name, values):
    conditions = []
    for value in _items(values):
        parts = value.split(";")
        match = _RELATIVE.match(parts[0])
        if match and len(parts) != 3:
            continue
        if match:
            operator = ">=" if parts[1] == "after" else "<="
            conditions.append(f"{name} {operator} {_relative_moment(parts[0], parts[2])}")
        elif len(parts) >= 2:
            try:
                date.fromisoformat(parts[0])
            except ValueError:
                raise RichFilterError(f"Not a date: {parts[0]!r}")
            operator = ">=" if "after" in parts[1:] else "<="
            conditions.append(f"{name} {operator} {quote(parts[0])}")
        else:
            try:
                date.fromisoformat(parts[0])
            except ValueError:
                raise RichFilterError(f"Not a date: {parts[0]!r}")
            conditions.append(f"{name} = {quote(parts[0])}")
    return conditions


def legacy_filters_to_pql(filters):
    """The PQL for an old view's flat ``filters`` dict.

    Keys the converter does not know are left out, as they are in ``rich_filters`` (``strict=False``).
    """
    filters = filters or {}
    others = {key: value for key, value in filters.items() if key not in LEGACY_DATES}
    # The converter's tree is a leaf or an AND of leaves, so its text joins with AND as it is
    parts = [rich_filters_to_pql(LegacyToRichFiltersConverter().convert(others, strict=False))]
    for key, name in LEGACY_DATES.items():
        parts.extend(_legacy_date(name, filters.get(key) or []))
    return " AND ".join(part for part in parts if part)


def view_query_to_pql(rich_filters, filters):
    """The PQL of a view that has no ``pql``: its chips when it has them, else its old flat filters."""
    if rich_filters:
        return rich_filters_to_pql(rich_filters)
    return legacy_filters_to_pql(filters)
