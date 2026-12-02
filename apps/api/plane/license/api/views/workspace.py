# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

# Python imports
import uuid

# Third party imports
from rest_framework.response import Response
from rest_framework import status
from django.db import IntegrityError, transaction
from django.db.models import Count, F, Func, OuterRef, Q

# Module imports
from plane.app.views.base import BaseAPIView
from plane.license.api.permissions import InstanceAdminPermission
from plane.db.models import Workspace, WorkspaceMember, Project
from plane.license.api.serializers import WorkspaceSerializer
from plane.utils.constants import RESTRICTED_WORKSPACE_SLUGS

ADMIN = 20


class InstanceWorkSpaceAvailabilityCheckEndpoint(BaseAPIView):
    permission_classes = [InstanceAdminPermission]

    def get(self, request):
        slug = request.GET.get("slug", False)

        if not slug or slug == "":
            return Response(
                {"error": "Workspace Slug is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        workspace = Workspace.objects.filter(slug__iexact=slug).exists() or slug in RESTRICTED_WORKSPACE_SLUGS
        return Response({"status": not workspace}, status=status.HTTP_200_OK)


class InstanceWorkSpaceEndpoint(BaseAPIView):
    model = Workspace
    serializer_class = WorkspaceSerializer
    permission_classes = [InstanceAdminPermission]

    def get(self, request):
        project_count = (
            Project.objects.filter(workspace_id=OuterRef("id"))
            .order_by()
            .annotate(count=Func(F("id"), function="Count"))
            .values("count")
        )

        member_count = (
            WorkspaceMember.objects.filter(workspace=OuterRef("id"), member__is_bot=False, is_active=True)
            .select_related("owner")
            .order_by()
            .annotate(count=Func(F("id"), function="Count"))
            .values("count")
        )

        workspaces = Workspace.objects.annotate(total_projects=project_count, total_members=member_count)

        # Add search functionality
        search = request.query_params.get("search", None)
        if search:
            workspaces = workspaces.filter(name__icontains=search)

        return self.paginate(
            request=request,
            queryset=workspaces,
            on_results=lambda results: WorkspaceSerializer(results, many=True).data,
            max_per_page=10,
            default_per_page=10,
        )

    def post(self, request):
        try:
            serializer = WorkspaceSerializer(data=request.data)

            slug = request.data.get("slug", False)
            name = request.data.get("name", False)

            if not name or not slug:
                return Response(
                    {"error": "Both name and slug are required"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if len(name) > 80 or len(slug) > 48:
                return Response(
                    {"error": "The maximum length for name is 80 and for slug is 48"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if serializer.is_valid(raise_exception=True):
                serializer.save(owner=request.user)
                # Create Workspace member
                _ = WorkspaceMember.objects.create(
                    workspace_id=serializer.data["id"],
                    member=request.user,
                    role=20,
                    company_role=request.data.get("company_role", ""),
                )
                return Response(serializer.data, status=status.HTTP_201_CREATED)
            return Response(
                [serializer.errors[error][0] for error in serializer.errors],
                status=status.HTTP_400_BAD_REQUEST,
            )

        except IntegrityError as e:
            if "already exists" in str(e):
                return Response(
                    {"slug": "The workspace with the slug already exists"},
                    status=status.HTTP_409_CONFLICT,
                )


class InstanceWorkSpaceDetailEndpoint(BaseAPIView):
    """One workspace in God mode (E03, E05): GET shows it with its members and projects; PATCH takes ``mcp_enabled``
    (/mcp on or off) and ``owner_id`` (an active member who becomes owner and admin)."""

    permission_classes = [InstanceAdminPermission]

    def get(self, request, pk):
        workspace = Workspace.objects.select_related("owner").filter(pk=pk).first()
        if workspace is None:
            return Response({"error": "Workspace not found"}, status=status.HTTP_404_NOT_FOUND)
        members = (
            WorkspaceMember.objects.filter(workspace=workspace)
            .select_related("member")
            .order_by("-is_active", "-role", "member__display_name")
        )
        projects = (
            Project.objects.filter(workspace=workspace)
            .annotate(
                total_members=Count(
                    "project_projectmember",
                    filter=Q(project_projectmember__is_active=True, project_projectmember__deleted_at__isnull=True),
                )
            )
            .order_by("name")
        )
        return Response(
            {
                **WorkspaceSerializer(workspace).data,
                "members": [
                    {
                        "id": str(row.member_id),
                        "email": row.member.email,
                        "display_name": row.member.display_name,
                        "is_bot": row.member.is_bot,
                        "role": row.role,
                        "is_active": row.is_active,
                    }
                    for row in members
                ],
                "projects": [
                    {
                        "id": str(project.id),
                        "identifier": project.identifier,
                        "name": project.name,
                        "total_members": project.total_members,
                        "archived_at": project.archived_at,
                    }
                    for project in projects
                ],
            },
            status=status.HTTP_200_OK,
        )

    def patch(self, request, pk):
        workspace = Workspace.objects.filter(pk=pk).first()
        if workspace is None:
            return Response({"error": "Workspace not found"}, status=status.HTTP_404_NOT_FOUND)
        body = request.data if isinstance(request.data, dict) else {}
        if not body or set(body) - {"mcp_enabled", "owner_id"}:
            return Response({"error": "Send mcp_enabled or owner_id"}, status=status.HTTP_400_BAD_REQUEST)
        if "mcp_enabled" in body and not isinstance(body["mcp_enabled"], bool):
            return Response({"error": "mcp_enabled must be true or false"}, status=status.HTTP_400_BAD_REQUEST)
        owner = None
        if "owner_id" in body:
            owner = (
                WorkspaceMember.objects.filter(
                    workspace=workspace, member_id=_uuid(body["owner_id"]), member__is_bot=False, is_active=True
                )
                .select_related("member")
                .first()
            )
            if owner is None:
                return Response(
                    {"error": "The new owner must be an active member of the workspace"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        with transaction.atomic():
            fields = ["updated_at"]
            if "mcp_enabled" in body:
                workspace.mcp_enabled = body["mcp_enabled"]
                fields.append("mcp_enabled")
            if owner is not None:
                workspace.owner = owner.member
                fields.append("owner")
                if owner.role != ADMIN:
                    owner.role = ADMIN
                    owner.save(update_fields=["role", "updated_at"])
            workspace.save(update_fields=fields)
        return Response(WorkspaceSerializer(workspace).data, status=status.HTTP_200_OK)


def _uuid(value):
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError, AttributeError):
        return None
