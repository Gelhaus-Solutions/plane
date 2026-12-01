# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""A workspace's own audit log (E14) for its admins: filtered, paged, or as CSV with ?export=csv."""

from rest_framework import status
from rest_framework.response import Response

from plane.app.permissions import ROLE, allow_permission
from plane.app.views.base import BaseAPIView
from plane.db.models import AuditEvent, Workspace
from plane.utils.audit import AuditFilterError, csv_response, event_row, filter_events


class WorkspaceAuditEventEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN], level="WORKSPACE")
    def get(self, request, slug):
        workspace = Workspace.objects.get(slug=slug)
        params = request.GET.copy()
        params.pop("workspace_id", None)
        try:
            events = filter_events(AuditEvent.objects.filter(workspace_id=workspace.id), params)
        except AuditFilterError as error:
            return Response({"error": str(error)}, status=status.HTTP_400_BAD_REQUEST)
        if request.GET.get("export") == "csv":
            return csv_response(events, f"audit-log-{workspace.slug}.csv")
        return self.paginate(
            request=request,
            queryset=events,
            on_results=lambda rows: [event_row(event) for event in rows],
            default_per_page=50,
            max_per_page=100,
        )
