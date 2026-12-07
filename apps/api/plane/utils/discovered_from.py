# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""A follow-up carries a discovered-from link (E31): the work item it came out of, named when it is created."""

import json

from django.core.serializers.json import DjangoJSONEncoder
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from plane.bgtasks.issue_activities_task import issue_activity
from plane.db.models import IssueRelation
from plane.utils.creation_rules import is_uuid
from plane.utils.host import base_host

FIELD = "discovered_from"
RELATION = "discovered_from"


def find_origin(request, visible):
    """The work item named in ``discovered_from`` and the error Response when it names none the caller may see.

    ``visible`` is the queryset of work items of the workspace the caller may view."""
    value = request.data.get(FIELD) if hasattr(request.data, "get") else None
    if value in (None, ""):
        return None, None
    origin = visible.filter(pk=value).first() if is_uuid(value) else None
    if origin is None:
        return None, Response(
            {FIELD: "discovered_from is the id of a work item in this workspace"}, status=status.HTTP_400_BAD_REQUEST
        )
    return origin, None


def link(request, issue, origin):
    """Record that ``issue`` was discovered from ``origin``, with the activity entries both sides show."""
    IssueRelation.objects.get_or_create(
        issue=issue,
        related_issue=origin,
        defaults={
            "relation_type": RELATION,
            "project_id": issue.project_id,
            "workspace_id": issue.workspace_id,
            "created_by": request.user,
            "updated_by": request.user,
        },
    )
    issue_activity.delay(
        type="issue_relation.activity.created",
        requested_data=json.dumps(
            {"relation_type": RELATION, "issues": [str(origin.id)], "filed": True}, cls=DjangoJSONEncoder
        ),
        actor_id=str(request.user.id),
        issue_id=str(issue.id),
        project_id=str(issue.project_id),
        current_instance=None,
        epoch=int(timezone.now().timestamp()),
        notification=True,
        origin=base_host(request=request, is_app=True),
    )
