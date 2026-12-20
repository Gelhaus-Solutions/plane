# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Which work items a user may read, across projects.

Relations and history entries name work items of other projects, so what lists them asks here before naming one.
"""

from django.db.models import Exists, OuterRef, Q

from plane.db.models import Issue
from plane.db.models.project import ROLE


def visible_issues_q(user, prefix=""):
    """
    Limit to issues (reached through ``prefix``) in projects where ``user`` is an
    active project member. Guests see only issues they created unless the
    project enables ``guest_view_all_features``.

    Use within a single ``filter()`` call so every condition shares one
    project-member join.
    """
    member = f"{prefix}project__project_projectmember__"
    return Q(**{f"{member}member": user, f"{member}is_active": True, f"{member}deleted_at__isnull": True}) & (
        Q(**{f"{member}role__gt": ROLE.GUEST.value})
        | Q(**{f"{prefix}project__guest_view_all_features": True})
        | Q(**{f"{prefix}created_by": user})
    )


def visible_issue_ids(user):
    """The ids of the work items ``user`` may read, as a subquery. Deleted ones are included: history still names
    them, and a list that leaves them out does so itself."""
    return Issue.all_objects.filter(visible_issues_q(user)).values("id")


def hidden_issue_ids(user, ids):
    """Those of ``ids`` that are work items ``user`` may not read, as strings. Ids of other things are left out."""
    if not ids:
        return set()
    hidden = Issue.all_objects.filter(pk__in=ids).exclude(pk__in=visible_issue_ids(user))
    return {str(pk) for pk in hidden.values_list("id", flat=True)}


def without_hidden_references(activities, user):
    """History entries without those that name a work item ``user`` may not read. Relation and parent entries hold
    the other item's id in ``old_identifier`` or ``new_identifier`` and its key as the value."""
    hidden = Issue.all_objects.exclude(pk__in=visible_issue_ids(user))
    return activities.filter(
        ~Exists(hidden.filter(pk=OuterRef("old_identifier"))),
        ~Exists(hidden.filter(pk=OuterRef("new_identifier"))),
    )
