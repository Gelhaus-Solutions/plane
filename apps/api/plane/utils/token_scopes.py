# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Token scopes (E34): what a bot or session token may reach, checked on every public API request.

Every MCP tool call replays the caller's token on public API requests, so the same checks hold over ``/mcp``.

- **Projects.** A token naming projects reaches only those. A route that names a project (by id, or by a work item
  key) outside them is refused. A workspace-wide route is refused unless it reads no project's data
  (``WORKSPACE_READS``), keeps the session's own lifecycle (``SESSION_VIEWS``), or narrows its answer to the token's
  projects (``limit_to_token_projects``).
- **Verbs.** ``access`` is read (only GET, HEAD and OPTIONS, refused in the authentication class), comment (reads,
  comments, questions and agent activity, and the session's own lifecycle) or write. ``can_delete`` off refuses every
  DELETE but giving up the token's own claim or question; ``can_close_others`` off refuses moving a work item into a
  completed or cancelled state while another agent holds it.

Views are named by class, so a check reads the same whether the request came over HTTP or from ``/mcp``.
"""

import uuid

from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import SAFE_METHODS

from plane.db.models import IssueAssignee, Project, State, WorkItemClaim

CLOSED_GROUPS = ("completed", "cancelled")

MCP_VIEWS = frozenset({"MCPEndpoint"})

SESSION_VIEWS = frozenset(
    {
        "AgentSessionListCreateAPIEndpoint",
        "AgentSessionDetailAPIEndpoint",
        "AgentSessionHeartbeatAPIEndpoint",
        "AgentSessionEndAPIEndpoint",
        "AgentSessionInboxAPIEndpoint",
        "AgentSessionInboxAckAPIEndpoint",
        "AgentSessionWorkAPIEndpoint",
    }
)

# What a comment token may send besides reads
COMMENT_VIEWS = frozenset(
    {
        "IssueCommentListCreateAPIEndpoint",
        "IssueCommentDetailAPIEndpoint",
        "WorkItemQuestionListAPIEndpoint",
        "WorkItemQuestionAPIEndpoint",
        "WorkItemAgentActivityAPIEndpoint",
    }
)

# Deleting these gives up the token's own coordination, not anyone's content
DELETE_ALWAYS = frozenset({"WorkItemClaimAPIEndpoint", "WorkItemQuestionAPIEndpoint"})

# Workspace-wide routes a project-scoped token may read: no project's data, or narrowed to its projects
WORKSPACE_READS = frozenset(
    {
        "UserEndpoint",
        "WorkspaceMemberAPIEndpoint",
        "WorkspaceMemberLiteAPIEndpoint",
        "ProjectListCreateAPIEndpoint",
        "ProjectListLiteAPIEndpoint",
        "PriorityListCreateAPIEndpoint",
        "PriorityDetailAPIEndpoint",
        "StateGroupListCreateAPIEndpoint",
        "StateGroupDetailAPIEndpoint",
        "PropertyListCreateAPIEndpoint",
        "PropertyDetailAPIEndpoint",
        "PropertyOptionListCreateAPIEndpoint",
        "PropertyOptionDetailAPIEndpoint",
    }
)

WORK_ITEM_DETAIL_VIEWS = frozenset({"IssueDetailAPIEndpoint"})


def _view_name(request):
    view = (getattr(request, "parser_context", None) or {}).get("view")
    return type(view).__name__ if view is not None else ""


def _kwargs(request):
    return (getattr(request, "parser_context", None) or {}).get("kwargs") or {}


def token_project_ids(request):
    """The projects the request's token is limited to, or None when it reaches all of the user's."""
    api_token = getattr(request, "api_token", None)
    if api_token is None or not api_token.project_ids:
        return None
    return {str(project_id) for project_id in api_token.project_ids}


def limit_to_token_projects(queryset, request, field="pk"):
    scope = token_project_ids(request)
    return queryset if scope is None else queryset.filter(**{f"{field}__in": scope})


def _named_project_id(request, view_name, kwargs):
    """The project a route names, as a string; '' when it names none; None when the name matches no project."""
    if kwargs.get("project_id"):
        return str(kwargs["project_id"])
    if view_name == "ProjectDetailAPIEndpoint" and kwargs.get("pk"):
        return str(kwargs["pk"])
    if kwargs.get("project_identifier"):
        project_id = (
            Project.objects.filter(workspace__slug=kwargs.get("slug"), identifier__iexact=kwargs["project_identifier"])
            .values_list("id", flat=True)
            .first()
        )
        return str(project_id) if project_id else None
    return ""


def _check_projects(request, api_token, view_name, kwargs):
    scope = {str(project_id) for project_id in api_token.project_ids}
    project_id = _named_project_id(request, view_name, kwargs)
    if project_id:
        if project_id not in scope:
            raise PermissionDenied("This API token does not reach that project")
        return
    if project_id is None:
        return  # an unknown work item key: the view answers 404
    if view_name in MCP_VIEWS or view_name in SESSION_VIEWS:
        return
    if view_name in WORKSPACE_READS and request.method in SAFE_METHODS:
        return
    raise PermissionDenied("This API token is limited to some projects: use a project's own routes")


def _state_group(project_id, value):
    if not value:
        return None
    states = State.objects.filter(project_id=project_id)
    try:
        uuid.UUID(str(value))
        states = states.filter(pk=value)
    except ValueError:
        states = states.filter(name__iexact=str(value))
    return states.values_list("group", flat=True).first()


def held_by_another_agent(issue_id, api_token):
    """Whether another agent holds the work item: an open claim by another session, or another bot assigned to it."""
    claims = WorkItemClaim.objects.filter(issue_id=issue_id, ended_at__isnull=True)
    if api_token.agent_session_id:
        claims = claims.exclude(session_id=api_token.agent_session_id)
    else:
        claims = claims.exclude(session__bot__user_id=api_token.user_id)
    if claims.exists():
        return True
    return (
        IssueAssignee.objects.filter(issue_id=issue_id, assignee__is_bot=True)
        .exclude(assignee_id=api_token.user_id)
        .exists()
    )


def _check_close_others(request, api_token, kwargs):
    data = request.data if isinstance(request.data, dict) else {}
    value = data.get("state") or data.get("state_id")
    if _state_group(kwargs.get("project_id"), value) not in CLOSED_GROUPS:
        return
    if held_by_another_agent(kwargs.get("pk"), api_token):
        raise PermissionDenied("This API token may not close a work item another agent holds")


def enforce(request, api_token):
    """Refuses the request when the token's scopes do not allow it; called once the token is known."""
    view_name = _view_name(request)
    kwargs = _kwargs(request)
    unsafe = request.method not in SAFE_METHODS

    if api_token.access == "comment" and unsafe:
        if view_name not in COMMENT_VIEWS | SESSION_VIEWS | MCP_VIEWS:
            raise PermissionDenied("This API token may only read and comment")
    if not api_token.can_delete and request.method == "DELETE" and view_name not in DELETE_ALWAYS:
        raise PermissionDenied("This API token may not delete")
    if api_token.project_ids:
        _check_projects(request, api_token, view_name, kwargs)
    if (
        not api_token.can_close_others
        and request.method in ("PATCH", "PUT")
        and view_name in WORK_ITEM_DETAIL_VIEWS
        and kwargs.get("pk")
    ):
        _check_close_others(request, api_token, kwargs)


def scope_fields(api_token):
    """The scope of a token, to copy onto a token derived from it or replacing it."""
    return {
        "access": api_token.access,
        "project_ids": list(api_token.project_ids or []),
        "can_delete": api_token.can_delete,
        "can_close_others": api_token.can_close_others,
    }
