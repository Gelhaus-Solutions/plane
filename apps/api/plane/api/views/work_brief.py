# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The work brief on the public API (E32): what an agent needs to start on a work item, in one request."""

from rest_framework import status
from rest_framework.response import Response

from plane.app.permissions import ProjectEntityPermission
from plane.db.models import Issue
from plane.utils import work_brief

from .base import BaseAPIView
from .issue import guest_cannot_view_issue


class WorkItemBriefAPIEndpoint(BaseAPIView):
    """GET the brief of one work item; ``detail`` is concise (the default) or detailed."""

    permission_classes = [ProjectEntityPermission]

    def get(self, request, slug, project_id, issue_id):
        detail = request.GET.get("detail") or "concise"
        if detail not in work_brief.DETAILS:
            return Response(
                {"error": f"detail is one of: {', '.join(work_brief.DETAILS)}"}, status=status.HTTP_400_BAD_REQUEST
            )
        issue = Issue.issue_objects.select_related("project", "state", "parent__project", "parent__state").get(
            workspace__slug=slug, project_id=project_id, pk=issue_id
        )
        # a restricted guest sees only the items it created
        if guest_cannot_view_issue(request.user.id, issue, slug):
            raise Issue.DoesNotExist()
        return Response(work_brief.brief(issue, detail, viewer=request.user), status=status.HTTP_200_OK)
