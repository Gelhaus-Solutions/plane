# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Relation types (E12): the built-in rows, and reading a relation name a caller wrote into what is stored."""

from django.db import IntegrityError, transaction
from django.db.models import Q

from plane.db.models import BUILTIN_RELATION_TYPES, IssueRelation, IssueRelationType

# The names relations are listed under, then the two the pickers never listed
LISTED_NAMES = (
    "blocking",
    "blocked_by",
    "duplicate",
    "relates_to",
    "start_before",
    "start_after",
    "finish_before",
    "finish_after",
)
BUILTIN_NAMES = (*LISTED_NAMES, "implemented_by", "implements")


def builtin_relation_types(workspace_id):
    """The workspace's built-in relation types by key, made on first use."""
    rows = {row.key: row for row in IssueRelationType.objects.filter(workspace_id=workspace_id, is_builtin=True)}
    for spec in BUILTIN_RELATION_TYPES:
        if spec["key"] in rows:
            continue
        try:
            with transaction.atomic():
                rows[spec["key"]] = IssueRelationType.objects.create(
                    workspace_id=workspace_id,
                    is_builtin=True,
                    is_symmetric=spec["key"] == spec["inverse_key"],
                    **spec,
                )
        except IntegrityError:
            rows[spec["key"]] = IssueRelationType.objects.get(workspace_id=workspace_id, key=spec["key"])
    return rows


def custom_relation_types(workspace_id):
    return IssueRelationType.objects.filter(workspace_id=workspace_id, is_builtin=False).order_by("created_at")


def resolve_relation(workspace_id, name):
    """What a relation named ``name`` is stored as: ``(stored key, reversed)``, or None for a name nobody defined.

    ``reversed`` means the URL work item is the row's ``related_issue``: ``blocking`` stores a ``blocked_by`` row the
    other way round. A symmetric type is never reversed.
    """
    name = str(name or "").strip()
    if not name:
        return None
    if name in BUILTIN_NAMES:
        # Imported here: the mapper is the one place the built-in directions live
        from plane.utils.issue_relation_mapper import get_actual_relation

        stored = get_actual_relation(name)
        return stored, stored != name
    row = custom_relation_types(workspace_id).filter(Q(key=name) | Q(inverse_key=name)).first()
    if row is None:
        return None
    return row.key, name != row.key and not row.is_symmetric


def inverse_relations(workspace_id):
    """Every stored key and the name the other work item reads it by, built-in and custom."""
    pairs = {spec["key"]: spec["inverse_key"] for spec in BUILTIN_RELATION_TYPES}
    pairs.update({row.key: row.inverse_key for row in custom_relation_types(workspace_id)})
    return pairs


def inverse_relation(workspace_id, name):
    """The name the other work item reads ``name`` by; a name nobody defined is its own inverse."""
    for key, inverse in inverse_relations(workspace_id).items():
        if name == key:
            return inverse
        if name == inverse:
            return key
    return name


def relation_names(workspace_id):
    """The group names a work item's relations are listed under: the built-in ones, then each custom type's."""
    names = list(LISTED_NAMES)
    for row in custom_relation_types(workspace_id):
        names.append(row.key)
        if not row.is_symmetric:
            names.append(row.inverse_key)
    return names


def name_taken(workspace_id, name, exclude_id=None):
    """Whether ``name`` already stands for a relation in the workspace, as a key or as an inverse."""
    if name in BUILTIN_NAMES:
        return True
    rows = custom_relation_types(workspace_id).filter(Q(key=name) | Q(inverse_key=name))
    if exclude_id:
        rows = rows.exclude(pk=exclude_id)
    return rows.exists()


def relations_in_use(workspace_id, key):
    return IssueRelation.objects.filter(workspace_id=workspace_id, relation_type=key).count()
