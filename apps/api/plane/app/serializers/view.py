# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

# Third party imports
from rest_framework import serializers
from rest_framework.fields import empty

# Module imports
from .base import DynamicBaseSerializer
from plane.db.models import IssueView
from plane.utils.filters import LegacyToRichFiltersConverter
from plane.utils.issue_filters import issue_filters
from plane.utils.pql.backend import PQLQueryError
from plane.utils.pql.compiler import PQLContext, compile_pql
from plane.utils.pql.errors import PQLError
from plane.utils.pql.rich_filters import RichFilterError, rich_filters_to_pql, view_query_to_pql


class ViewIssueListSerializer(serializers.Serializer):
    def get_assignee_ids(self, instance):
        return [assignee.assignee_id for assignee in instance.issue_assignee.all()]

    def get_label_ids(self, instance):
        return [label.label_id for label in instance.label_issue.all()]

    def get_module_ids(self, instance):
        return [module.module_id for module in instance.issue_module.all()]

    def to_representation(self, instance):
        data = {
            "id": instance.id,
            "name": instance.name,
            "state_id": instance.state_id,
            "sort_order": instance.sort_order,
            "completed_at": instance.completed_at,
            "estimate_point": instance.estimate_point_id,
            "priority": instance.priority,
            "start_date": instance.start_date,
            "target_date": instance.target_date,
            "sequence_id": instance.sequence_id,
            "project_id": instance.project_id,
            "parent_id": instance.parent_id,
            "cycle_id": instance.cycle_id,
            "sub_issues_count": instance.sub_issues_count,
            "created_at": instance.created_at,
            "updated_at": instance.updated_at,
            "created_by": instance.created_by_id,
            "updated_by": instance.updated_by_id,
            "attachment_count": instance.attachment_count,
            "link_count": instance.link_count,
            "is_draft": instance.is_draft,
            "archived_at": instance.archived_at,
            "state__group": instance.state.group if instance.state else None,
            "assignee_ids": self.get_assignee_ids(instance),
            "label_ids": self.get_label_ids(instance),
            "module_ids": self.get_module_ids(instance),
        }
        return data


class IssueViewSerializer(DynamicBaseSerializer):
    is_favorite = serializers.BooleanField(read_only=True)

    class Meta:
        model = IssueView
        fields = "__all__"
        # Audit fields are set server-side by BaseModel.save().
        read_only_fields = [
            "workspace",
            "project",
            "query",
            "owned_by",
            "access",
            "is_locked",
            "created_by",
            "updated_by",
        ]

    def _workspace_slug(self):
        if "slug" in self.context:
            return self.context["slug"]
        view = self.context.get("view")
        return view.kwargs.get("slug") if view is not None else None

    def _check_pql(self, text):
        request = self.context.get("request")
        if request is None:
            return
        try:
            compile_pql(text, PQLContext.for_request(request, self._workspace_slug()))
        except PQLError as error:
            self._pql_error = error
            raise serializers.ValidationError({"pql": error.message})

    def run_validation(self, data=empty):
        value = super().run_validation(data)
        if value.get("pql"):
            self._check_pql(value["pql"])
        return value

    def is_valid(self, *, raise_exception=False):
        """A refused query keeps its position as a number, as on the work item lists."""
        self._pql_error = None
        valid = super().is_valid(raise_exception=False)
        if not valid and self._pql_error is not None:
            self._errors = PQLQueryError(self._pql_error).detail
            if raise_exception:
                raise PQLQueryError(self._pql_error)
        elif not valid and raise_exception:
            raise serializers.ValidationError(self.errors)
        return valid

    def validate(self, attrs):
        """A view's query is PQL. It comes as ``pql``, or as chips (``rich_filters``) or the old flat ``filters``,
        which are written out as PQL. ``pql`` and chips in one request are refused: there would be two queries."""
        attrs = super().validate(attrs)
        if not any(key in attrs for key in ("pql", "rich_filters", "filters")):
            return attrs

        pql = (attrs.get("pql") or "").strip()
        rich = attrs.get("rich_filters") or {}
        legacy = attrs.get("filters") or {}

        if pql:
            if rich or legacy:
                raise serializers.ValidationError({"pql": "Send pql, or rich_filters, not both."})
            attrs["pql"] = pql
            attrs["rich_filters"] = {}
            attrs["filters"] = {}
            return attrs

        try:
            if rich:
                attrs["pql"] = rich_filters_to_pql(rich)
            else:
                attrs["pql"] = view_query_to_pql({}, legacy)
                # The chip form of old flat filters, for clients that still read it
                attrs["rich_filters"] = LegacyToRichFiltersConverter().convert(legacy, strict=False) if legacy else {}
        except RichFilterError as error:
            raise serializers.ValidationError({"rich_filters" if rich else "filters": str(error)})
        if not attrs["pql"]:
            # Nothing left to filter by
            attrs["rich_filters"] = {}
            attrs["filters"] = {}
        return attrs

    def create(self, validated_data):
        query_params = validated_data.get("filters", {})
        if bool(query_params):
            validated_data["query"] = issue_filters(query_params, "POST")
        else:
            validated_data["query"] = {}
        return IssueView.objects.create(**validated_data)

    def update(self, instance, validated_data):
        query_params = validated_data.get("filters", {})
        if bool(query_params):
            validated_data["query"] = issue_filters(query_params, "POST")
        else:
            validated_data["query"] = {}
        validated_data["query"] = issue_filters(query_params, "PATCH")
        return super().update(instance, validated_data)
