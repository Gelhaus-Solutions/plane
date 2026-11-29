# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Workspace properties for the web app (D39, D49): the Properties settings page (r15-02) with its editor (r9-15), the
properties box in the detail and peek, and the list columns.

Everyone in the workspace reads the properties; admins add, change and delete them. A property's values on a work
item are read by the item's project members and changed by its members and admins.
"""

from django.db import IntegrityError, transaction
from django.db.models import Count
from django.template.defaultfilters import slugify
from rest_framework import status
from rest_framework.response import Response

from plane.api.serializers import WorkItemPropertySerializer
from plane.app.permissions import ROLE, allow_permission
from plane.app.views.base import BaseAPIView
from plane.db.models import (
    Issue,
    PropertyShownAs,
    Workspace,
    WorkItemProperty,
    WorkItemPropertyOption,
    WorkItemPropertyValue,
)
from plane.utils.issue_filters import filter_valid_uuids
from plane.utils.properties import PropertyValueError, read_value, set_values

# The most work items one list-column request reads values for
MAX_ISSUES = 500


def _item_counts(workspace_id):
    """How many work items carry a value of each property, archived and deleted items left out."""
    rows = (
        WorkItemPropertyValue.objects.filter(
            workspace_id=workspace_id, issue__deleted_at__isnull=True, issue__archived_at__isnull=True
        )
        .values("property_id")
        .annotate(count=Count("issue_id", distinct=True))
    )
    return {row["property_id"]: row["count"] for row in rows}


def _data(prop, counts):
    data = WorkItemPropertySerializer(prop).data
    data["issue_count"] = counts.get(prop.id, 0)
    return data


def _property(slug, pk):
    return WorkItemProperty.objects.filter(workspace__slug=slug, pk=pk).prefetch_related("options").first()


def _options(entries):
    """The options a request names, in order: a list of {id?, name, color?}; None when the shape is wrong."""
    if not isinstance(entries, list):
        return None
    if not all(isinstance(entry, dict) and str(entry.get("name") or "").strip() for entry in entries):
        return None
    return entries


def _sync_options(prop, entries):
    """Make the property's options the ones named, in that order. An option left out goes, with its values."""
    existing = {str(option.id): option for option in prop.options.all()}
    named = {str(entry.get("id")) for entry in entries if entry.get("id")}
    for key, option in list(existing.items()):
        if key not in named:
            WorkItemPropertyValue.objects.filter(value_option=option).delete()
            option.delete()
            del existing[key]
    for index, entry in enumerate(entries):
        sequence = (index + 1) * 10000
        option = existing.get(str(entry.get("id"))) if entry.get("id") else None
        if option is None:
            WorkItemPropertyOption.objects.create(
                property=prop, name=entry["name"].strip(), color=entry.get("color") or "", sequence=sequence
            )
            continue
        option.name = entry["name"].strip()
        option.color = entry.get("color") or option.color
        option.sequence = sequence
        option.save()


class WorkspacePropertiesEndpoint(BaseAPIView):
    """The workspace's properties in order, each with its options and how many work items carry a value."""

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER, ROLE.GUEST], level="WORKSPACE")
    def get(self, request, slug):
        workspace = Workspace.objects.get(slug=slug)
        counts = _item_counts(workspace.id)
        properties = WorkItemProperty.objects.filter(workspace=workspace).prefetch_related("options")
        return Response([_data(prop, counts) for prop in properties], status=status.HTTP_200_OK)

    @allow_permission([ROLE.ADMIN], level="WORKSPACE")
    def post(self, request, slug):
        workspace = Workspace.objects.get(slug=slug)
        serializer = WorkItemPropertySerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        entries = _options(request.data.get("options") or [])
        if entries is None:
            return Response({"options": "A list of {name, color}"}, status=status.HTTP_400_BAD_REQUEST)
        last = WorkItemProperty.objects.filter(workspace=workspace).order_by("-sequence").first()
        try:
            with transaction.atomic():
                prop = serializer.save(
                    workspace=workspace,
                    name=slugify(serializer.validated_data["display_name"]),
                    sequence=(last.sequence + 10000) if last else 65535,
                )
                _sync_options(prop, entries)
        except IntegrityError:
            return Response(
                {"error": "A property with this name, or an option with the same name twice, already exists"},
                status=status.HTTP_409_CONFLICT,
            )
        return Response(_data(_property(slug, prop.id), {}), status=status.HTTP_201_CREATED)


class WorkspacePropertyDetailEndpoint(BaseAPIView):
    @allow_permission([ROLE.ADMIN], level="WORKSPACE")
    def patch(self, request, slug, pk):
        prop = _property(slug, pk)
        if prop is None:
            return Response({"error": "Property not found"}, status=status.HTTP_404_NOT_FOUND)
        serializer = WorkItemPropertySerializer(prop, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        entries = _options(request.data["options"]) if "options" in request.data else []
        if entries is None:
            return Response({"options": "A list of {id, name, color}"}, status=status.HTTP_400_BAD_REQUEST)
        if prop.is_multi and serializer.validated_data.get("is_multi") is False:
            several = (
                WorkItemPropertyValue.objects.filter(property=prop)
                .values("issue_id")
                .annotate(count=Count("id"))
                .filter(count__gt=1)
            )
            if several.exists():
                return Response(
                    {"is_multi": "Some work items carry several values, so it keeps taking several"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        extra = {}
        if "display_name" in serializer.validated_data:
            extra["name"] = slugify(serializer.validated_data["display_name"])
        try:
            with transaction.atomic():
                prop = serializer.save(**extra)
                if "options" in request.data:
                    _sync_options(prop, entries)
        except IntegrityError:
            return Response(
                {"error": "A property with this name, or an option with the same name twice, already exists"},
                status=status.HTTP_409_CONFLICT,
            )
        return Response(_data(_property(slug, pk), _item_counts(prop.workspace_id)), status=status.HTTP_200_OK)

    @allow_permission([ROLE.ADMIN], level="WORKSPACE")
    def delete(self, request, slug, pk):
        prop = _property(slug, pk)
        if prop is None:
            return Response({"error": "Property not found"}, status=status.HTTP_404_NOT_FOUND)
        with transaction.atomic():
            WorkItemPropertyValue.objects.filter(property=prop).delete()
            prop.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


def _issue(slug, project_id, issue_id):
    return Issue.issue_objects.filter(workspace__slug=slug, project_id=project_id, pk=issue_id).first()


class WorkItemPropertiesEndpoint(BaseAPIView):
    """The values of the workspace's active properties on one work item, keyed by property id: the properties box."""

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER, ROLE.GUEST])
    def get(self, request, slug, project_id, issue_id):
        issue = _issue(slug, project_id, issue_id)
        if issue is None:
            return Response({"error": "Work item not found"}, status=status.HTTP_404_NOT_FOUND)
        rows = {}
        for row in WorkItemPropertyValue.objects.filter(issue=issue):
            rows.setdefault(row.property_id, []).append(row)
        properties = WorkItemProperty.objects.filter(workspace_id=issue.workspace_id, is_active=True)
        return Response(
            {str(prop.id): read_value(prop, rows.get(prop.id, [])) for prop in properties},
            status=status.HTTP_200_OK,
        )


class WorkItemPropertyEndpoint(BaseAPIView):
    """One property's value on one work item: replace it (PUT {"value": ...}, null or [] clears it)."""

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER])
    def put(self, request, slug, project_id, issue_id, property_id):
        issue = _issue(slug, project_id, issue_id)
        prop = WorkItemProperty.objects.filter(workspace__slug=slug, pk=property_id).first()
        if issue is None or prop is None:
            return Response({"error": "Work item or property not found"}, status=status.HTTP_404_NOT_FOUND)
        if "value" not in request.data:
            return Response({"error": "Pass value"}, status=status.HTTP_400_BAD_REQUEST)
        try:
            value = set_values(issue, prop, request.data["value"])
        except PropertyValueError as error:
            return Response({"error": str(error)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"property_id": str(prop.id), "value": value}, status=status.HTTP_200_OK)


class WorkspacePropertyValuesEndpoint(BaseAPIView):
    """The list-column properties' values (D49) on the work items named in ?issues=, of the caller's projects only."""

    @allow_permission([ROLE.ADMIN, ROLE.MEMBER, ROLE.GUEST], level="WORKSPACE")
    def get(self, request, slug):
        ids = filter_valid_uuids([item for item in request.GET.get("issues", "").split(",") if item][:MAX_ISSUES])
        properties = list(
            WorkItemProperty.objects.filter(workspace__slug=slug, is_active=True, shown_as=PropertyShownAs.LIST)
        )
        if not ids or not properties:
            return Response({}, status=status.HTTP_200_OK)
        issue_ids = set(
            Issue.issue_objects.filter(
                workspace__slug=slug,
                pk__in=ids,
                project__project_projectmember__member=request.user,
                project__project_projectmember__is_active=True,
            ).values_list("id", flat=True)
        )
        rows = {}
        for row in WorkItemPropertyValue.objects.filter(issue_id__in=issue_ids, property__in=properties):
            rows.setdefault((row.issue_id, row.property_id), []).append(row)
        return Response(
            {
                str(issue_id): {
                    str(prop.id): read_value(prop, rows.get((issue_id, prop.id), []))
                    for prop in properties
                    if (issue_id, prop.id) in rows
                }
                for issue_id in issue_ids
            },
            status=status.HTTP_200_OK,
        )
