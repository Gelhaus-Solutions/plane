# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Provenance of text (E34): whether a comment, a description or an answer came from a person of the workspace, an
agent, or from outside it.

It is read from who wrote the text, which every write path already records, so no path can leave it out:

- ``agent``: written through an agent session, or by a bot;
- ``human``: written by a member of the workspace (any role, also one who has since left it);
- ``external``: anyone else, such as a visitor of a published board, or no author at all.
"""

from plane.db.models import IssueActivity, WorkspaceMember

HUMAN, AGENT, EXTERNAL = "human", "agent", "external"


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


def resolver(context):
    """The request's resolver, kept in a serializer's context (shared by every row of a list)."""
    if context is None:
        return ProvenanceResolver()
    return context.setdefault("provenance", ProvenanceResolver())
