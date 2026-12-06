# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Workspace relation types (E12): the built-in pairs and the workspace's own, such as "fixes" and "fixed by"."""

from django.db import IntegrityError, transaction
from django.db.models import Count, OuterRef, Subquery
from rest_framework import status
from rest_framework.permissions import SAFE_METHODS
from rest_framework.response import Response

from plane.api.serializers import IssueRelationTypeSerializer
from plane.app.permissions import WorkspaceEntityPermission, WorkspaceOwnerPermission
from plane.db.models import IssueRelation, IssueRelationType, Workspace
from plane.utils.relation_types import builtin_relation_types

from .base import BaseAPIView


class _RelationTypePermissions:
    def get_permissions(self):
        if self.request.method in SAFE_METHODS:
            return [WorkspaceEntityPermission()]
        return [WorkspaceOwnerPermission()]


def _with_use(workspace_id):
    uses = (
        IssueRelation.objects.filter(workspace_id=workspace_id, relation_type=OuterRef("key"))
        .order_by()
        .values("relation_type")
        .annotate(count=Count("id"))
        .values("count")
    )
    return IssueRelationType.objects.filter(workspace_id=workspace_id).annotate(in_use=Subquery(uses))


class RelationTypeListCreateAPIEndpoint(_RelationTypePermissions, BaseAPIView):
    model = IssueRelationType
    serializer_class = IssueRelationTypeSerializer

    def get(self, request, slug):
        workspace = Workspace.objects.get(slug=slug)
        builtin_relation_types(workspace.id)
        rows = _with_use(workspace.id).order_by("-is_builtin", "created_at")
        return Response(IssueRelationTypeSerializer(rows, many=True).data, status=status.HTTP_200_OK)

    def post(self, request, slug):
        workspace = Workspace.objects.get(slug=slug)
        serializer = IssueRelationTypeSerializer(data=request.data, context={"workspace_id": workspace.id})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        try:
            with transaction.atomic():
                serializer.save(workspace=workspace, is_builtin=False)
        except IntegrityError:
            return Response({"error": "A relation type with this key exists"}, status=status.HTTP_409_CONFLICT)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class RelationTypeDetailAPIEndpoint(_RelationTypePermissions, BaseAPIView):
    """A built-in pair is read-only; a custom type's labels, colour and description change, its names never."""

    model = IssueRelationType
    serializer_class = IssueRelationTypeSerializer

    def _type(self, slug, pk):
        return _with_use(Workspace.objects.get(slug=slug).id).get(pk=pk)

    def get(self, request, slug, pk):
        return Response(IssueRelationTypeSerializer(self._type(slug, pk)).data, status=status.HTTP_200_OK)

    def patch(self, request, slug, pk):
        relation_type = self._type(slug, pk)
        if relation_type.is_builtin:
            return Response({"error": "A built-in relation type cannot be changed"}, status=status.HTTP_400_BAD_REQUEST)
        serializer = IssueRelationTypeSerializer(relation_type, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        if relation_type.is_symmetric:
            # Both sides read the same
            relation_type.inverse_name = relation_type.name
            relation_type.save(update_fields=["inverse_name", "updated_at"])
        return Response(IssueRelationTypeSerializer(self._type(slug, pk)).data, status=status.HTTP_200_OK)

    def delete(self, request, slug, pk):
        relation_type = self._type(slug, pk)
        if relation_type.is_builtin:
            return Response({"error": "A built-in relation type cannot be deleted"}, status=status.HTTP_400_BAD_REQUEST)
        if relation_type.in_use:
            return Response(
                {"error": f"{relation_type.in_use} work item relations use this type", "in_use": relation_type.in_use},
                status=status.HTTP_409_CONFLICT,
            )
        relation_type.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
