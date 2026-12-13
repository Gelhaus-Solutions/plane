# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Provenance of text (E34): whether a comment, a description or an answer came from a person of the workspace, an
agent, or from outside it.

It is read from who wrote the text, which every write path already records, so no path can leave it out:

- ``agent``: written through an agent session, or by a bot;
- ``human``: written by a member of the workspace (any role, also one who has since left it);
- ``external``: anyone else, such as a visitor of a published board, or no author at all.

Only some of it may wake an agent session (PLANE-262, the operator's decision 2026-12-02): what an agent or Plane
wrote, and what a member above guest wrote. A guest's or an outsider's words wait in the inbox until the session
reads it.
"""

from plane.db.models import IssueActivity, ProjectMember, WorkspaceMember

HUMAN, AGENT, EXTERNAL = "human", "agent", "external"
GUEST, ADMIN = 5, 20


class ProvenanceResolver:
    """Loads each workspace's members once, so a list of comments costs one query."""

    def __init__(self):
        self._members = {}

    def _members_of(self, workspace_id):
        if workspace_id not in self._members:
            self._members[workspace_id] = dict(
                WorkspaceMember.objects.filter(workspace_id=workspace_id).values_list("member_id", "member__is_bot")
            )
        return self._members[workspace_id]

    def of(self, workspace_id, actor_id, agent_session_id=None):
        if agent_session_id:
            return AGENT
        members = self._members_of(workspace_id)
        if actor_id is None or actor_id not in members:
            return EXTERNAL
        return AGENT if members[actor_id] else HUMAN

    def of_comment(self, comment):
        return self.of(comment.workspace_id, comment.actor_id, comment.agent_session_id)

    def of_description(self, issue):
        """Who last wrote the work item's description: its latest description change, or its creation."""
        last = (
            IssueActivity.objects.filter(issue_id=issue.id)
            .filter(field="description")
            .order_by("-created_at")
            .values_list("actor_id", "agent_session_id")
            .first()
        ) or (
            IssueActivity.objects.filter(issue_id=issue.id, verb="created")
            .order_by("created_at")
            .values_list("actor_id", "agent_session_id")
            .first()
        )
        actor_id, agent_session_id = last if last else (issue.created_by_id, None)
        return self.of(issue.workspace_id, actor_id, agent_session_id)


def may_wake(provenance, workspace_id, project_id, actor_id):
    """Whether text of this provenance, by this actor, may wake a session; ``project_id`` is the work item's project.

    A person counts as above guest as the project's permissions see them: an active member of the workspace above
    guest who is an active member of the project above guest, or of the project at all as a workspace admin.
    """
    if provenance is None or provenance == AGENT:
        return True
    if provenance != HUMAN or actor_id is None:
        return False
    workspace_role = (
        WorkspaceMember.objects.filter(workspace_id=workspace_id, member_id=actor_id, is_active=True)
        .values_list("role", flat=True)
        .first()
    )
    if workspace_role is None or workspace_role <= GUEST:
        return False
    if project_id is None:
        return True
    project_role = (
        ProjectMember.objects.filter(project_id=project_id, member_id=actor_id, is_active=True)
        .values_list("role", flat=True)
        .first()
    )
    return project_role is not None and (project_role > GUEST or workspace_role >= ADMIN)


def resolver(context):
    """The request's resolver, kept in a serializer's context (shared by every row of a list)."""
    if context is None:
        return ProvenanceResolver()
    return context.setdefault("provenance", ProvenanceResolver())
