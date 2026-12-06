# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Creation rules per work item type and project (E31): the required fields and defaults for what agents create."""

from rest_framework import status
from rest_framework.permissions import SAFE_METHODS
from rest_framework.response import Response

from plane.app.permissions import ProjectAdminPermission, ProjectEntityPermission
from plane.db.models import Project, ProjectIssueType
from plane.utils import creation_rules

from .base import BaseAPIView


def _row(row):
    return {
        "type_id": str(row.issue_type_id),
        "name": row.issue_type.name,
        "is_default": row.issue_type.is_default,
        "creation_rules": row.creation_rules or {"required": [], "defaults": {}},
    }


class _Permissions:
    def get_permissions(self):
        if self.request.method in SAFE_METHODS:
            return [ProjectEntityPermission()]
        return [ProjectAdminPermission()]


class CreationRulesListAPIEndpoint(_Permissions, BaseAPIView):
    """The work item types of a project with their creation rules."""

    model = ProjectIssueType

    def get(self, request, slug, project_id):
        rows = ProjectIssueType.objects.filter(project_id=project_id, workspace__slug=slug).select_related("issue_type")
        return Response([_row(row) for row in rows], status=status.HTTP_200_OK)


class CreationRulesAPIEndpoint(_Permissions, BaseAPIView):
    """One type's rules in a project; a put replaces them, an empty object clears them."""

    model = ProjectIssueType

    def _row(self, slug, project_id, type_id):
        return (
            ProjectIssueType.objects.filter(project_id=project_id, workspace__slug=slug, issue_type_id=type_id)
            .select_related("issue_type")
            .first()
        )

    def get(self, request, slug, project_id, type_id):
        row = self._row(slug, project_id, type_id)
        if row is None:
            return Response({"error": "That work item type is not in this project"}, status=status.HTTP_404_NOT_FOUND)
        return Response(_row(row), status=status.HTTP_200_OK)

    def put(self, request, slug, project_id, type_id):
        row = self._row(slug, project_id, type_id)
        if row is None:
            return Response({"error": "That work item type is not in this project"}, status=status.HTTP_404_NOT_FOUND)
        rules = request.data.get("creation_rules", request.data) if hasattr(request.data, "get") else request.data
        kept, errors = creation_rules.clean(rules, Project.objects.get(pk=project_id))
        if errors:
            return Response(errors, status=status.HTTP_400_BAD_REQUEST)
        row.creation_rules = kept if kept.get("required") or kept.get("defaults") else {}
        row.save(update_fields=["creation_rules", "updated_at"])
        return Response(_row(row), status=status.HTTP_200_OK)
