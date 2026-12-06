# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The change feed (E32): the work items that changed after a cursor, in a workspace or one project.

A consumer reads a page, keeps ``next_cursor`` and asks again. A work item that changed several times between two
reads comes once, as it is now; one that was deleted comes as a tombstone. A change counts when ``updated_at`` (or
``deleted_at``, which a queryset delete sets without touching ``updated_at``) moved past the cursor, so a write that
skips ``updated_at`` is not seen. Rows younger than ``SETTLE`` are held back: ``updated_at`` is taken when the row is
saved, before its transaction commits, and a row that commits late must not fall behind a cursor that already passed it.
"""

import base64
import binascii
import datetime

from django.db.models import Q
from django.db.models.functions import Coalesce, Greatest
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from drf_spectacular.utils import OpenApiParameter, OpenApiTypes, extend_schema
from rest_framework import status
from rest_framework.response import Response

from plane.api.serializers import IssueSerializer
from plane.app.permissions import ProjectEntityPermission, WorkspaceUserPermission
from plane.db.models import Issue
from plane.utils.openapi import EXPAND_PARAMETER, FIELDS_PARAMETER

from .base import BaseAPIView
from .work_item_query import _list_queryset, visible_work_items

SETTLE = datetime.timedelta(seconds=5)
DEFAULT_LIMIT = 100
MAX_LIMIT = 1000

FEED_PARAMETERS = [
    OpenApiParameter(
        "cursor",
        OpenApiTypes.STR,
        description="The next_cursor of the previous page. Without cursor and since, the feed starts at now.",
    ),
    OpenApiParameter(
        "since",
        OpenApiTypes.DATETIME,
        description="Start at this moment instead (ISO 8601 with an offset); ignored when cursor is given.",
    ),
    OpenApiParameter(
        "limit", OpenApiTypes.INT, description=f"Changes per page, up to {MAX_LIMIT} (default {DEFAULT_LIMIT})."
    ),
    FIELDS_PARAMETER,
    EXPAND_PARAMETER,
]


def encode_cursor(moment, pk=None):
    text = f"{moment.isoformat()}|{pk or ''}"
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def decode_cursor(cursor):
    """``(moment, id or None)``; ``ValueError`` when the cursor is not one this feed gave out."""
    try:
        text = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
        stamp, _, pk = text.partition("|")
        moment = datetime.datetime.fromisoformat(stamp)
    except (binascii.Error, UnicodeDecodeError, ValueError):
        raise ValueError("cursor is not a cursor of this feed")
    if timezone.is_naive(moment):
        raise ValueError("cursor is not a cursor of this feed")
    return moment, pk or None


class _ChangeFeedMixin:
    def feed_response(self, request, queryset):
        try:
            limit = int(request.GET.get("limit", DEFAULT_LIMIT))
        except ValueError:
            return Response({"error": "limit must be a number"}, status=status.HTTP_400_BAD_REQUEST)
        limit = min(max(limit, 1), MAX_LIMIT)

        settled = timezone.now() - SETTLE
        cursor = request.GET.get("cursor")
        since = request.GET.get("since")
        after_id = None
        if cursor:
            try:
                after, after_id = decode_cursor(cursor)
            except ValueError as error:
                return Response({"error": str(error)}, status=status.HTTP_400_BAD_REQUEST)
        elif since:
            after = parse_datetime(since)
            if after is None or timezone.is_naive(after):
                return Response(
                    {"error": "since must be an ISO 8601 moment with an offset, such as 2026-12-06T10:00:00Z"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        else:
            return Response(
                {"results": [], "next_cursor": encode_cursor(settled), "has_more": False}, status=status.HTTP_200_OK
            )

        queryset = queryset.annotate(changed_at=Greatest("updated_at", Coalesce("deleted_at", "updated_at")))
        queryset = queryset.filter(changed_at__lte=settled)
        if after_id:
            queryset = queryset.filter(Q(changed_at__gt=after) | Q(changed_at=after, id__gt=after_id))
        else:
            queryset = queryset.filter(changed_at__gt=after)

        rows = list(_list_queryset(queryset).order_by("changed_at", "id")[: limit + 1])
        has_more = len(rows) > limit
        rows = rows[:limit]

        live = [row for row in rows if row.deleted_at is None]
        data = IssueSerializer(live, many=True, fields=self.fields, expand=self.expand).data
        serialized = {str(row.id): item for row, item in zip(live, data)}
        results = [
            {
                "model": "work_item",
                "id": str(row.id),
                "project_id": str(row.project_id),
                "action": "delete" if row.deleted_at is not None else "upsert",
                "changed_at": row.changed_at.isoformat(),
                "object": None if row.deleted_at is not None else serialized.get(str(row.id)),
            }
            for row in rows
        ]
        next_cursor = encode_cursor(rows[-1].changed_at, rows[-1].id) if rows else cursor or encode_cursor(after)
        return Response(
            {"results": results, "next_cursor": next_cursor, "has_more": has_more}, status=status.HTTP_200_OK
        )


def _feed_queryset(slug, user, project_id=None):
    queryset = Issue.all_objects.filter(workspace__slug=slug, is_draft=False)
    if project_id is not None:
        queryset = queryset.filter(project_id=project_id)
    # Triage items stay out until they are accepted, as in the lists
    queryset = queryset.filter(Q(deleted_at__isnull=False) | ~Q(state__group="triage"))
    return visible_work_items(queryset, user)


class WorkspaceWorkItemChangesAPIEndpoint(_ChangeFeedMixin, BaseAPIView):
    """Changed work items across every project the caller belongs to."""

    permission_classes = [WorkspaceUserPermission]
    use_read_replica = True

    @extend_schema(
        operation_id="list_workspace_work_item_changes",
        tags=["Work Items"],
        summary="Work item changes in a workspace",
        description="Work items that changed after a cursor, in every project you are a member of.",
        parameters=FEED_PARAMETERS,
    )
    def get(self, request, slug):
        return self.feed_response(request, _feed_queryset(slug, request.user))


class ProjectWorkItemChangesAPIEndpoint(_ChangeFeedMixin, BaseAPIView):
    """Changed work items of one project."""

    permission_classes = [ProjectEntityPermission]
    use_read_replica = True

    @extend_schema(
        operation_id="list_project_work_item_changes",
        tags=["Work Items"],
        summary="Work item changes in a project",
        description="Work items of a project that changed after a cursor.",
        parameters=FEED_PARAMETERS,
    )
    def get(self, request, slug, project_id):
        return self.feed_response(request, _feed_queryset(slug, request.user, project_id))
