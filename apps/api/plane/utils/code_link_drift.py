# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The drift digest (E33): where Plane and the code disagree, once a day per workspace.

Two kinds of item. A started item nobody has touched for STALE_DAYS: no claim, no commit or pull request, no comment,
no agent activity, no edit. And an item whose change reached the default branch but which sits in an open group,
because the move to Review never came or a person moved it back before the merge was seen.
"""

from datetime import timedelta

from django.db.models import Exists, OuterRef, Subquery
from django.utils import timezone

from plane.db.models import (
    AgentActivity,
    CodeLink,
    CodeLinkDigest,
    GithubAppInstallation,
    Issue,
    IssueActivity,
    IssueComment,
    Workspace,
    WorkItemClaim,
)

STALE_DAYS = 3
LIST_LIMIT = 100
OPEN_GROUPS = ("backlog", "unstarted", "started")


def _entry(issue, since=None):
    return {
        "id": str(issue.id),
        "key": f"{issue.project.identifier}-{issue.sequence_id}",
        "name": issue.name,
        "state": issue.state.name if issue.state_id else None,
        "since": (since or issue.updated_at).isoformat(),
    }


def _in_review():
    return {"state__state_group__key": "review"}


def stale_items(workspace, now=None):
    """Started items, Review apart, with nothing happening to them for STALE_DAYS."""
    now = now or timezone.now()
    cutoff = now - timedelta(days=STALE_DAYS)
    issues = (
        Issue.issue_objects.filter(workspace=workspace, state__group="started", updated_at__lt=cutoff)
        .exclude(**_in_review())
        .exclude(Exists(WorkItemClaim.objects.filter(issue=OuterRef("pk"), ended_at__isnull=True)))
        .exclude(Exists(CodeLink.objects.filter(issue=OuterRef("pk"), occurred_at__gte=cutoff)))
        .exclude(Exists(IssueComment.objects.filter(issue=OuterRef("pk"), created_at__gte=cutoff)))
        .exclude(Exists(AgentActivity.objects.filter(issue=OuterRef("pk"), created_at__gte=cutoff)))
        .select_related("project", "state")
        .order_by("updated_at")
    )
    return [_entry(issue) for issue in issues[:LIST_LIMIT]]


def merged_open_items(workspace):
    """Items with a change on the default branch, still open, and not moved since that change landed."""
    landed = (
        CodeLink.objects.filter(issue=OuterRef("pk"), on_default_branch=True)
        .order_by("-occurred_at")
        .values("occurred_at")[:1]
    )
    last_move = (
        IssueActivity.objects.filter(issue=OuterRef("pk"), field="state")
        .order_by("-created_at")
        .values("created_at")[:1]
    )
    issues = (
        Issue.issue_objects.filter(workspace=workspace, state__group__in=OPEN_GROUPS)
        .exclude(**_in_review())
        .annotate(landed_at=Subquery(landed), moved_at=Subquery(last_move))
        .filter(landed_at__isnull=False)
        .select_related("project", "state")
        .order_by("-landed_at")
    )
    # Not moved since the change landed: a person moving it back after the merge settles it
    return [
        _entry(issue, issue.landed_at) for issue in issues if issue.moved_at is None or issue.moved_at < issue.landed_at
    ][:LIST_LIMIT]


def workspaces_with_code_link():
    ids = GithubAppInstallation.objects.filter(workspace__isnull=False, removed_at__isnull=True).values("workspace_id")
    return Workspace.objects.filter(pk__in=ids)


def build_digest(workspace, now=None):
    """The day's digest of ``workspace``, made once: a second run on the same day replaces it."""
    now = now or timezone.now()
    digest, _ = CodeLinkDigest.objects.update_or_create(
        workspace=workspace,
        day=now.date(),
        defaults={"stale": stale_items(workspace, now), "merged_open": merged_open_items(workspace)},
    )
    return digest
