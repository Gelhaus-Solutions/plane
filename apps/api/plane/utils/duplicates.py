# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The duplicate guard (E31): open work items of the same project whose titles say what a new one says."""

import re

from plane.db.models import Issue

WORD = re.compile(r"[a-z0-9]+")
STOP_WORDS = {
    "a",
    "an",
    "and",
    "at",
    "be",
    "by",
    "for",
    "from",
    "in",
    "is",
    "it",
    "of",
    "on",
    "or",
    "the",
    "to",
    "with",
}
CLOSED_GROUPS = ("completed", "cancelled")
# Titles count as alike when they share at least two words and most of the words either of them has
MIN_SHARED = 2
MIN_OVERLAP = 0.6
LIMIT = 3
SCANNED = 2000


def words(title):
    return {word for word in WORD.findall((title or "").lower()) if len(word) > 1 and word not in STOP_WORDS}


def likely_duplicates(issue):
    """Up to three open items of the issue's project with a title like its own, the closest first."""
    mine = words(issue.name)
    if len(mine) < MIN_SHARED:
        return []
    candidates = (
        Issue.issue_objects.filter(project_id=issue.project_id)
        .exclude(pk=issue.pk)
        .exclude(state__group__in=CLOSED_GROUPS)
        .order_by("-created_at")
        .values("id", "name", "sequence_id", "project__identifier", "state__group")[:SCANNED]
    )
    scored = []
    for other in candidates:
        theirs = words(other["name"])
        shared = mine & theirs
        if len(shared) < MIN_SHARED:
            continue
        overlap = len(shared) / len(mine | theirs)
        if overlap >= MIN_OVERLAP:
            scored.append((overlap, other))
    scored.sort(key=lambda pair: -pair[0])
    return [
        {
            "id": str(other["id"]),
            "key": f"{other['project__identifier']}-{other['sequence_id']}",
            "name": other["name"],
            "state_group": other["state__group"],
        }
        for _, other in scored[:LIMIT]
    ]
