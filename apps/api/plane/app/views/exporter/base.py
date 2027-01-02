# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

# Python imports
from datetime import timedelta
from uuid import UUID

# Django imports
from django.http import HttpResponseRedirect
from django.utils import timezone

# Third Party imports
from rest_framework import status
from rest_framework.response import Response

from plane.app.permissions import allow_permission, ROLE
from plane.app.serializers import ExporterHistorySerializer
from plane.bgtasks.export_task import issue_export_task
from plane.db.models import ExporterHistory, Project, ProjectMember, Workspace
from plane.settings.storage import S3Storage
from plane.throttles.export import ExportRateThrottle
from plane.utils.audit import record
from plane.utils.order_queryset import EXPORTER_HISTORY_ORDER_BY_ALLOWLIST, sanitize_order_by

# Module imports
from .. import BaseAPIView

# How long an export can be downloaded, and how long the link to the file works once the API has handed it out
EXPORT_LIFETIME = timedelta(days=7)
FILE_LINK_SECONDS = 60


class ExportIssuesEndpoint(BaseAPIView):
    model = ExporterHistory
    serializer_class = ExporterHistorySerializer
    throttle_classes = [ExportRateThrottle]

    @allow_permission(allowed_roles=[ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def post(self, request, slug):
        # Get the workspace
        workspace = Workspace.objects.get(slug=slug)

        provider = request.data.get("provider", False)
        multiple = request.data.get("multiple", False)

        if provider in ["csv", "xlsx", "json"]:
            # An empty list, or no project key, selects every project
            selection = request.data.get("project", [])
            try:
                if not isinstance(selection, list):
                    raise ValueError
                selected_ids = {UUID(str(project_id)) for project_id in selection}
            except ValueError:
                return Response(
                    {"error": "project must be a list of project IDs"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # The projects the export task reads: each one the user is an active member of, once
            project_ids = Project.objects.filter(
                workspace__slug=slug,
                project_projectmember__member=request.user,
                project_projectmember__is_active=True,
                project_projectmember__deleted_at__isnull=True,
                archived_at__isnull=True,
            ).values_list("id", flat=True)
            project_ids = [
                str(project_id) for project_id in project_ids if not selected_ids or project_id in selected_ids
            ]

            exporter = ExporterHistory.objects.create(
                workspace=workspace,
                project=project_ids,
                initiated_by=request.user,
                provider=provider,
                type="issue_exports",
            )
            record(
                "work_items.exported",
                workspace_id=workspace.id,
                target=exporter,
                target_label=provider,
                after={"provider": provider, "projects": project_ids},
            )

            issue_export_task.delay(
                provider=exporter.provider,
                workspace_id=workspace.id,
                project_ids=project_ids,
                token_id=exporter.token,
                multiple=multiple,
                slug=slug,
            )
            return Response(
                {"message": "Once the export is ready you will be able to download it"},
                status=status.HTTP_200_OK,
            )
        else:
            return Response(
                {"error": f"Provider '{provider}' not found."},
                status=status.HTTP_400_BAD_REQUEST,
            )

    @allow_permission(allowed_roles=[ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def get(self, request, slug):
        # Users see only the exports they initiated.
        exporter_history = ExporterHistory.objects.filter(
            workspace__slug=slug, type="issue_exports", initiated_by=request.user
        ).select_related("workspace", "initiated_by")

        if request.GET.get("per_page", False) and request.GET.get("cursor", False):
            return self.paginate(
                order_by=sanitize_order_by(
                    request.GET.get("order_by", "-created_at"), EXPORTER_HISTORY_ORDER_BY_ALLOWLIST, "-created_at"
                ),
                request=request,
                queryset=exporter_history,
                on_results=lambda exporter_history: ExporterHistorySerializer(exporter_history, many=True).data,
            )
        else:
            return Response(
                {"error": "per_page and cursor are required"},
                status=status.HTTP_400_BAD_REQUEST,
            )


class ExportIssuesDownloadEndpoint(BaseAPIView):
    """Download an export: for the person who made it, while they may still see every project in it."""

    def may_still_see(self, exporter, user):
        memberships = ProjectMember.objects.filter(
            member=user, workspace_id=exporter.workspace_id, project_id__in=exporter.project or [], is_active=True
        )
        restricted = memberships.filter(role=ROLE.GUEST.value, project__guest_view_all_features=False)
        own_items_only = (exporter.filters or {}).get("own_items_only", [])
        readable = memberships.exclude(pk__in=restricted.exclude(project_id__in=own_items_only).values("pk"))
        return set(exporter.project or []) <= set(readable.values_list("project_id", flat=True))

    @allow_permission(allowed_roles=[ROLE.ADMIN, ROLE.MEMBER], level="WORKSPACE")
    def get(self, request, slug, pk):
        exporter = (
            ExporterHistory.objects.filter(
                pk=pk,
                workspace__slug=slug,
                type="issue_exports",
                initiated_by=request.user,
                status="completed",
                created_at__gt=timezone.now() - EXPORT_LIFETIME,
            )
            .exclude(key="")
            .first()
        )
        if exporter is None:
            return Response({"error": "Export not found"}, status=status.HTTP_404_NOT_FOUND)
        if not self.may_still_see(exporter, request.user):
            return Response(
                {"error": "You no longer have access to every project in this export"},
                status=status.HTTP_403_FORBIDDEN,
            )
        file_link = S3Storage(request=request).generate_presigned_url(
            exporter.key, expiration=FILE_LINK_SECONDS, filename=exporter.key.rsplit("/", 1)[-1]
        )
        return HttpResponseRedirect(file_link)
