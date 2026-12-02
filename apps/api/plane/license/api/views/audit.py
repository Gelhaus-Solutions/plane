# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""God mode: the audit log of the whole instance (E14), filtered, paged, or as CSV with ?export=csv."""

from rest_framework import status
from rest_framework.response import Response

from plane.db.models import AuditEvent
from plane.utils.audit import AuditFilterError, csv_response, event_row, filter_events

from .base import BaseAPIView


class InstanceAuditEventEndpoint(BaseAPIView):
    def get(self, request):
        try:
            events = filter_events(AuditEvent.objects.all(), request.GET)
        except AuditFilterError as error:
            return Response({"error": str(error)}, status=status.HTTP_400_BAD_REQUEST)
        if request.GET.get("export") == "csv":
            return csv_response(events, "audit-log.csv")
        return self.paginate(
            request=request,
            queryset=events,
            on_results=lambda rows: [event_row(event) for event in rows],
            default_per_page=50,
            max_per_page=100,
        )
