# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""A work brief (E32): one work item with what an agent needs to start on it, in one answer: its people and labels,
parent, relations, sub-items, latest comments, links, and where agents stand on it."""

from django.db.models import Q

from plane.db.models import Issue, IssueAssignee, IssueComment, IssueLabel, IssueLink, IssueRelation
from plane.db.models.issue import IssueRelationChoices
from plane.utils import agent_assignments, agent_steering
from plane.utils.issue_visibility import visible_issue_ids

DETAILS = ("concise", "detailed")
CLOSED_GROUPS = ("completed", "cancelled")
# Per detail: how many comments, sub-items and agent activity entries, and where long texts are cut (None: never)
COMMENTS = {"concise": 5, "detailed": 20}
SUB_ITEMS = {"concise": 0, "detailed": 50}
ACTIVITY = {"concise": 3, "detailed": 20}
COMMENT_LIMIT = {"concise": 600, "detailed": None}
DESCRIPTION_LIMIT = {"concise": 2000, "detailed": None}


def _key(issue):
    return f"{issue.project.identifier}-{issue.sequence_id}"


def _ref(issue):
    return {
        "id": str(issue.id),
        "key": _key(issue),
        "name": issue.name,
        "state_group": issue.state.group if issue.state_id else None,
    }


def _cut(text, limit):
    """The text, and whether it was cut to ``limit`` characters."""
    text = (text or "").strip()
    if limit is None or len(text) <= limit:
        return text, False
    return text[:limit].rstrip(), True


def _relations(issue, viewer):
    """The related work items ``viewer`` may read; none without a viewer."""
    if viewer is None:
        return []
    reverse = getattr(IssueRelationChoices, "_REVERSE_MAPPING", {})
    visible = visible_issue_ids(viewer)
    rows = IssueRelation.objects.filter(
        Q(issue=issue, related_issue_id__in=visible) | Q(related_issue=issue, issue_id__in=visible),
        deleted_at__isnull=True,
    ).select_related("issue__project", "issue__state", "related_issue__project", "related_issue__state")
    out = []
    for row in rows:
        # A row reads from its issue: issue=A, related_issue=B, blocked_by means A is blocked by B
        if row.issue_id == issue.id:
            relation, other = row.relation_type, row.related_issue
        else:
            relation, other = reverse.get(row.relation_type, row.relation_type), row.issue
        if other.deleted_at is None:
            out.append({"relation": relation, **_ref(other)})
    return out


def _comments(issue, detail):
    comments = IssueComment.objects.filter(issue=issue, deleted_at__isnull=True)
    latest = list(comments.select_related("actor").order_by("-created_at")[: COMMENTS[detail]])
    entries = []
    for comment in reversed(latest):
        text, cut = _cut(comment.comment_stripped, COMMENT_LIMIT[detail])
        entries.append(
            {
                "id": str(comment.id),
                "author": comment.actor.display_name if comment.actor_id else None,
                "created_at": comment.created_at,
                "text": text,
                **({"cut": True} if cut else {}),
            }
        )
    return {"total": comments.count(), "latest": entries}


def _parent(issue, viewer):
    """The parent, if ``viewer`` may read it."""
    if viewer is None or not issue.parent_id or issue.parent.deleted_at is not None:
        return None
    return issue.parent if visible_issue_ids(viewer).filter(pk=issue.parent_id).exists() else None


def _sub_items(issue, detail, viewer):
    """The sub-items ``viewer`` may read, counted and listed; none without a viewer."""
    children = Issue.issue_objects.filter(parent=issue).select_related("project", "state")
    children = children.filter(pk__in=visible_issue_ids(viewer)) if viewer else children.none()
    total = children.count()
    out = {"total": total, "open": children.exclude(state__group__in=CLOSED_GROUPS).count()}
    if SUB_ITEMS[detail]:
        out["items"] = [_ref(child) for child in children.order_by("sequence_id")[: SUB_ITEMS[detail]]]
    return out


def _agents(issue, detail):
    overview = agent_steering.overview(issue)
    questions = [question for question in overview["questions"] if question["status"] == "open"]
    if detail == "concise":
        keep = ("id", "question", "options", "default_option", "deadline", "session")
        questions = [{key: question[key] for key in keep} for question in questions]
    return {
        "claim": overview["claim"],
        "agents": [agent_assignments.row_data(row, state) for row, state in agent_assignments.rows_for(issue)],
        "open_questions": questions,
        "recent_activity": overview["activity"][: ACTIVITY[detail]],
    }


def brief(issue, detail="concise", viewer=None):
    """The brief of ``issue`` for ``viewer``; ``detail`` is concise or detailed."""
    description, cut = _cut(issue.description_stripped, DESCRIPTION_LIMIT[detail])
    assignees = IssueAssignee.objects.filter(issue=issue, deleted_at__isnull=True).select_related("assignee")
    labels = IssueLabel.objects.filter(issue=issue, deleted_at__isnull=True).select_related("label")
    links = IssueLink.objects.filter(issue=issue, deleted_at__isnull=True).order_by("-created_at")
    parent = _parent(issue, viewer)
    return {
        "id": str(issue.id),
        "key": _key(issue),
        "name": issue.name,
        "project": {"id": str(issue.project_id), "identifier": issue.project.identifier, "name": issue.project.name},
        "state": (
            {"id": str(issue.state_id), "name": issue.state.name, "group": issue.state.group}
            if issue.state_id
            else None
        ),
        "priority": issue.priority,
        "start_date": issue.start_date,
        "target_date": issue.target_date,
        "created_at": issue.created_at,
        "updated_at": issue.updated_at,
        "assignees": [
            {"id": str(row.assignee_id), "display_name": row.assignee.display_name, "is_bot": row.assignee.is_bot}
            for row in assignees
        ],
        "labels": [row.label.name for row in labels],
        "parent": _ref(parent) if parent is not None else None,
        "description": description,
        **({"description_cut": True} if cut else {}),
        "relations": _relations(issue, viewer),
        "sub_items": _sub_items(issue, detail, viewer),
        "comments": _comments(issue, detail),
        "links": [{"title": link.title, "url": link.url} for link in links],
        "agent": _agents(issue, detail),
        "detail": detail,
    }
