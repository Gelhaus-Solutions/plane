# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Agent sessions and the agents on a work item, for the web app (E28, D46): the pickers list a bot's sessions, live
first, and assigning or delegating from the web goes through the same path as the API, so the session hears it."""

import uuid

from rest_framework import status
from rest_framework.response import Response

from plane.api.views.issue import is_restricted_guest
from plane.app.permissions import ROLE, allow_permission, issue_hidden_from_guest
from plane.db.models import AgentSession, Issue, IssueAssignee, WorkItemClaim
from plane.utils import agent_assignments, agent_board, agent_sessions, agent_steering
from plane.utils.agent_sessions import SessionError, session_data, sessions_in

from .. import BaseAPIView

PAGE_SIZE = 200
DEFAULT_STATUSES = (AgentSession.Status.LIVE, AgentSession.Status.AWAY)
STATUS_ORDER = {AgentSession.Status.LIVE: 0, AgentSession.Status.AWAY: 1, AgentSession.Status.ENDED: 2}


def _uuid_or_none(value):
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError):
        return None


def _with_holds(sessions, visible, board=False):
    """The sessions as the app shows them, each with the work items it holds (from the viewer's projects); for the
    Agents page (``board``) also what each touched and, once ended, what it handed over."""
    claims = WorkItemClaim.objects.filter(
        session__in=sessions, ended_at__isnull=True, issue__project_id__in=visible
    ).select_related("issue__project", "issue__state")
    holds = {}
    for claim in claims:
        holds.setdefault(claim.session_id, []).append(
            {
                **agent_board.item_ref(claim.issue),
                "state_group": agent_board.state_group(claim.issue),
                "claimed_at": claim.claimed_at,
                "status": claim.status,
                "status_text": claim.status_text,
            }
        )
    if board:
        states = agent_steering.session_states(sessions)
        touched = agent_board.touched([session.id for session in sessions], visible)
        handoffs = agent_board.handoffs(sessions, visible)
    results = []
    for session in sessions:
        data = session_data(session)
        data["bot"]["avatar_url"] = session.bot.user.avatar_url
        data["holds"] = holds.get(session.id, [])
        if board:
            data["touched"] = touched.get(session.id, [])
            data["handoff"] = handoffs.get(session.id)
            data["agent_state"] = states[session.id]
        results.append(data)
    return results


class WorkspaceAgentSessionsEndpoint(BaseAPIView):
    """The workspace's agent sessions, live first, each with what it holds; ``status`` picks live, away or ended.

    ``board=1`` is the Agents page: each session also lists what it touched and handed over, and ``queues`` lists
    every bot's queue (open items assigned or delegated to the bot alone, unclaimed).
    """

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def get(self, request, slug):
        wanted = [value for value in request.GET.get("status", "").split(",") if value in AgentSession.Status.values]
        sessions = sessions_in(slug).filter(status__in=wanted or DEFAULT_STATUSES)
        bot = _uuid_or_none(request.GET.get("bot"))
        if bot:
            sessions = sessions.filter(bot__user_id=bot)
        sessions = sorted(
            sessions[:PAGE_SIZE], key=lambda s: (STATUS_ORDER.get(s.status, 3), -s.last_seen_at.timestamp())
        )
        visible = agent_board.visible_project_ids(request.user, slug)
        board = request.GET.get("board") == "1"
        payload = {"results": _with_holds(sessions, visible, board=board)}
        if board:
            payload["queues"] = agent_board.queues(slug, visible)
        return Response(payload, status=status.HTTP_200_OK)


class WorkspaceAgentSessionEndpoint(BaseAPIView):
    """One session of the workspace, with what it holds: the card a chip opens."""

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER, ROLE.GUEST], level="WORKSPACE")
    def get(self, request, slug, pk):
        session = sessions_in(slug).filter(pk=pk).first()
        if session is None:
            return Response({"error": "Agent session not found"}, status=status.HTTP_404_NOT_FOUND)
        visible = agent_board.visible_project_ids(request.user, slug)
        return Response(_with_holds([session], visible)[0], status=status.HTTP_200_OK)


class WorkspaceAgentSessionPanelEndpoint(BaseAPIView):
    """The session panel (r6-10): the session with the items it touched, its claims, handoffs, inbox and recent
    activity."""

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def get(self, request, slug, pk):
        session = sessions_in(slug).filter(pk=pk).first()
        if session is None:
            return Response({"error": "Agent session not found"}, status=status.HTTP_404_NOT_FOUND)
        visible = agent_board.visible_project_ids(request.user, slug)
        data = _with_holds([session], visible, board=True)[0]
        data.update(agent_board.panel(session, visible))
        return Response(data, status=status.HTTP_200_OK)


class ProjectAgentRowsEndpoint(BaseAPIView):
    """The agents on a project's open work items, one entry per item that has a bot assignee or an open claim: what
    the list and board rows show next to the title (D46)."""

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER, ROLE.GUEST])
    def get(self, request, slug, project_id):
        # a restricted guest sees only the items it created
        own = {"issue__created_by": request.user} if is_restricted_guest(request.user.id, project_id, slug) else {}
        rows = (
            IssueAssignee.objects.filter(
                workspace__slug=slug,
                project_id=project_id,
                assignee__is_bot=True,
                **own,
                issue__deleted_at__isnull=True,
                issue__archived_at__isnull=True,
                issue__is_draft=False,
            )
            .exclude(issue__state__group__in=agent_assignments.CLOSED_GROUPS)
            .select_related("assignee", "agent_session")
            .order_by("created_at")
        )
        claims = WorkItemClaim.objects.filter(
            workspace__slug=slug, issue__project_id=project_id, ended_at__isnull=True, **own
        ).select_related("session__bot__user")
        by_issue = {}
        for row in rows:
            entry = by_issue.setdefault(str(row.issue_id), {"issue_id": str(row.issue_id), "agents": [], "claim": None})
            entry["agents"].append(agent_assignments.row_data(row, agent_assignments.row_state(row)))
        for claim in claims:
            entry = by_issue.setdefault(
                str(claim.issue_id), {"issue_id": str(claim.issue_id), "agents": [], "claim": None}
            )
            entry["claim"] = agent_assignments.claim_data(claim)
        # An item that waits for an answer shows it even when no agent is assigned or holds it
        open_questions = agent_steering.awaiting_input(
            workspace__slug=slug, project_id=project_id, issue__deleted_at__isnull=True, **own
        )
        for issue_id, question in open_questions.items():
            entry = by_issue.setdefault(issue_id, {"issue_id": issue_id, "agents": [], "claim": None})
            entry["question"] = question
        for entry in by_issue.values():
            entry.setdefault("question", None)
        return Response({"results": list(by_issue.values())}, status=status.HTTP_200_OK)


def _work_item(request, slug, project_id, issue_id):
    if issue_hidden_from_guest(request, slug, project_id, issue_id):
        return None
    return Issue.issue_objects.filter(workspace__slug=slug, project_id=project_id, pk=issue_id).first()


def _item_agents(issue):
    """The agents on a work item with where each stands, and the session that holds it."""
    claim = WorkItemClaim.objects.filter(issue=issue, ended_at__isnull=True).select_related("session__bot__user")
    claim = claim.first()
    return {
        "agents": [agent_assignments.row_data(row, state) for row, state in agent_assignments.rows_for(issue)],
        "claim": agent_assignments.claim_data(claim) if claim else None,
        "question": agent_steering.awaiting_input(issue=issue).get(str(issue.id)),
    }


class WorkItemAgentsEndpoint(BaseAPIView):
    """The agents on a work item: POST names a bot (its queue), one of its sessions, or a bot to delegate to; DELETE
    takes a bot off; GET lists them with where each stands (queue, session, or waiting after its session ended)."""

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER, ROLE.GUEST])
    def get(self, request, slug, project_id, issue_id):
        issue = _work_item(request, slug, project_id, issue_id)
        if issue is None:
            return Response({"error": "Work item not found"}, status=status.HTTP_404_NOT_FOUND)
        return Response(_item_agents(issue), status=status.HTTP_200_OK)

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER])
    def post(self, request, slug, project_id, issue_id):
        issue = _work_item(request, slug, project_id, issue_id)
        if issue is None:
            return Response({"error": "Work item not found"}, status=status.HTTP_404_NOT_FOUND)
        body = request.data if isinstance(request.data, dict) else {}
        session = None
        if body.get("session"):
            session = sessions_in(slug).filter(pk=_uuid_or_none(body["session"])).first()
            if session is None:
                return Response({"error": "Agent session not found"}, status=status.HTTP_404_NOT_FOUND)
        if body.get("bot"):
            bot = agent_assignments.find_bot(issue.workspace_id, _uuid_or_none(body["bot"]))
        else:
            bot = session.bot if session is not None else None
        if bot is None:
            return Response({"error": "Name a bot or a session of one"}, status=status.HTTP_400_BAD_REQUEST)
        delegate = body.get("delegate", False)
        if not isinstance(delegate, bool):
            return Response({"error": "delegate must be true or false"}, status=status.HTTP_400_BAD_REQUEST)
        try:
            agent_assignments.assign(issue, bot, session=session, delegate=delegate, actor=request.user)
        except SessionError as error:
            return Response({"error": str(error)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(_item_agents(issue), status=status.HTTP_200_OK)

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER])
    def delete(self, request, slug, project_id, issue_id):
        issue = _work_item(request, slug, project_id, issue_id)
        if issue is None:
            return Response({"error": "Work item not found"}, status=status.HTTP_404_NOT_FOUND)
        bot = agent_assignments.find_bot(issue.workspace_id, _uuid_or_none(request.GET.get("bot")))
        if bot is None:
            return Response({"error": "Name the bot to take off"}, status=status.HTTP_400_BAD_REQUEST)
        agent_assignments.unassign(issue, bot)
        return Response(_item_agents(issue), status=status.HTTP_200_OK)


class WorkItemClaimEndpoint(BaseAPIView):
    """A person releases the session's claim on a work item (the panel's Release button): DELETE ends it as released by
    a person and answers with the item's agents, as the agents endpoint does."""

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER])
    def delete(self, request, slug, project_id, issue_id):
        issue = _work_item(request, slug, project_id, issue_id)
        if issue is None:
            return Response({"error": "Work item not found"}, status=status.HTTP_404_NOT_FOUND)
        agent_sessions.release(issue)
        return Response(_item_agents(issue), status=status.HTTP_200_OK)
