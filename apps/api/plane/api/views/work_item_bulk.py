# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Bulk changes by PQL (E32): one request changes every work item of a project that a query matches, after a dry run
that says how many and which."""

import json

from django.core.serializers.json import DjangoJSONEncoder
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from plane.api.serializers import IssueSerializer
from plane.app.permissions import ProjectEntityPermission
from plane.bgtasks.issue_activities_task import issue_activity
from plane.bgtasks.webhook_task import model_activity
from plane.db.models import Issue, IssueAssignee, IssueLabel, Project
from plane.utils.host import base_host
from plane.utils.idempotency import idempotent
from plane.utils.pql.backend import apply_pql
from plane.utils.pql.compiler import PQLContext
from plane.utils.serializers import writable_data

from .base import BaseAPIView

# What a bulk change sets on every matched item, and the lists it adds to or takes from on each
FIELDS = ("state", "priority", "start_date", "target_date", "parent", "estimate_point", "type_id")
LIST_CHANGES = {
    "add_assignees": ("assignees", IssueAssignee, "assignee_id"),
    "remove_assignees": ("assignees", IssueAssignee, "assignee_id"),
    "add_labels": ("labels", IssueLabel, "label_id"),
    "remove_labels": ("labels", IssueLabel, "label_id"),
}
LIMIT_DEFAULT = 100
LIMIT_MAX = 200
SAMPLE = 10


def _bad(error, **extra):
    return Response({"error": error, **extra}, status=status.HTTP_400_BAD_REQUEST)


def _ref(issue):
    return {
        "id": str(issue.id),
        "key": f"{issue.project.identifier}-{issue.sequence_id}",
        "name": issue.name,
        "state": issue.state.name if issue.state_id else None,
    }


def _patch(issue, changes):
    """The PATCH body that applies ``changes`` to ``issue``: the plain fields, and its own lists with the adds and
    removes made."""
    data = {key: changes[key] for key in FIELDS if key in changes}
    for field in ("assignees", "labels"):
        add = [str(value) for value in changes.get(f"add_{field}") or []]
        remove = {str(value) for value in changes.get(f"remove_{field}") or []}
        if not add and not remove:
            continue
        _, model, column = LIST_CHANGES[f"add_{field}"]
        current = [
            str(value)
            for value in model.objects.filter(issue=issue, deleted_at__isnull=True).values_list(column, flat=True)
        ]
        kept = [value for value in current if value not in remove]
        data[field] = kept + [value for value in dict.fromkeys(add) if value not in kept]
    return data


class WorkItemBulkAPIEndpoint(BaseAPIView):
    """POST {"pql", "set", "dry_run", "limit"}. A dry run (the default) answers with how many work items the query
    matches, a sample, and any error the change would meet; with "dry_run": false each matched item is changed as a
    PATCH would change it, with a result per item."""

    permission_classes = [ProjectEntityPermission]

    @idempotent
    def post(self, request, slug, project_id):
        body = request.data if isinstance(request.data, dict) else {}
        pql = str(body.get("pql") or "").strip()
        if not pql:
            return _bad("pql names the work items to change")
        changes = body.get("set")
        if not isinstance(changes, dict) or not changes:
            return _bad("set is an object with the fields to change")
        unknown = sorted(set(changes) - set(FIELDS) - set(LIST_CHANGES))
        if unknown:
            return _bad(f"set cannot change {', '.join(unknown)}; it takes {', '.join((*FIELDS, *LIST_CHANGES))}")
        for name in LIST_CHANGES:
            if name in changes and not isinstance(changes[name], list):
                return _bad(f"{name} is a list of ids")
        dry_run = body.get("dry_run", True)
        if not isinstance(dry_run, bool):
            return _bad("dry_run is true or false")
        try:
            limit = int(body.get("limit", LIMIT_DEFAULT))
        except (TypeError, ValueError):
            limit = 0
        if not 1 <= limit <= LIMIT_MAX:
            return _bad(f"limit is a whole number from 1 to {LIMIT_MAX}")

        project = Project.objects.get(pk=project_id, workspace__slug=slug)
        matched = apply_pql(
            Issue.issue_objects.filter(workspace__slug=slug, project_id=project_id),
            pql,
            PQLContext.for_request(request, slug),
        )
        matched = matched.select_related("project", "state").order_by("sequence_id")
        count = matched.count()
        if dry_run:
            first = matched.first()
            errors = self._errors(project, first, changes) if first is not None else None
            answer = {"dry_run": True, "count": count, "limit": limit, "sample": [_ref(i) for i in matched[:SAMPLE]]}
            if errors:
                answer["errors"] = errors
            if count > limit:
                answer["error"] = f"More than limit {limit}: narrow the query or raise limit (at most {LIMIT_MAX})"
            return Response(answer, status=status.HTTP_200_OK)
        if count > limit:
            return _bad(
                f"The query matches {count} work items, more than limit {limit}: narrow it or raise limit "
                f"(at most {LIMIT_MAX})",
                count=count,
            )
        results = [self._change(request, slug, project, issue, changes) for issue in list(matched)]
        done = sum(1 for result in results if result["ok"])
        return Response(
            {"dry_run": False, "count": count, "done": done, "failed": count - done, "results": results},
            status=status.HTTP_200_OK,
        )

    def _serializer(self, project, issue, data):
        return IssueSerializer(
            issue, data=data, context={"project_id": project.id, "workspace_id": project.workspace_id}, partial=True
        )

    def _errors(self, project, issue, changes):
        serializer = self._serializer(project, issue, _patch(issue, changes))
        return None if serializer.is_valid() else serializer.errors

    def _change(self, request, slug, project, issue, changes):
        data = _patch(issue, changes)
        current_instance = json.dumps(IssueSerializer(issue).data, cls=DjangoJSONEncoder)
        serializer = self._serializer(project, issue, data)
        if not serializer.is_valid():
            return {**_ref(issue), "ok": False, "error": serializer.errors}
        serializer.save()
        accepted = writable_data(serializer, data)
        origin = base_host(request=request, is_app=True)
        issue_activity.delay(
            type="issue.activity.updated",
            requested_data=json.dumps(accepted, cls=DjangoJSONEncoder),
            actor_id=str(request.user.id),
            issue_id=str(issue.id),
            project_id=str(project.id),
            current_instance=current_instance,
            epoch=int(timezone.now().timestamp()),
            notification=True,
            origin=origin,
        )
        model_activity.delay(
            model_name="issue",
            model_id=str(issue.id),
            requested_data=accepted,
            current_instance=current_instance,
            actor_id=request.user.id,
            slug=slug,
            origin=origin,
        )
        issue.refresh_from_db()
        return {**_ref(issue), "ok": True}
