# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import re

from rest_framework import serializers

from .base import BaseSerializer
from plane.db.models import IssueRelationType
from plane.utils.relation_types import name_taken

KEY = re.compile(r"^[a-z][a-z0-9_]{0,39}$")


def slug(value):
    return re.sub(r"[^a-z0-9]+", "_", str(value).lower()).strip("_")[:40]


class IssueRelationTypeSerializer(BaseSerializer):
    """A relation type of a workspace (E12). ``key`` and ``inverse_key`` are the names relations are stored and
    read by; they are set when the type is made. ``name`` and ``inverse_name`` are what people see."""

    key = serializers.CharField(max_length=40, required=False)
    inverse_key = serializers.CharField(max_length=40, required=False)
    inverse_name = serializers.CharField(max_length=255, required=False, allow_blank=True)
    is_symmetric = serializers.BooleanField(required=False)
    in_use = serializers.SerializerMethodField()

    def get_in_use(self, obj):
        return getattr(obj, "in_use", None)

    class Meta:
        model = IssueRelationType
        fields = [
            "id",
            "key",
            "inverse_key",
            "name",
            "inverse_name",
            "is_symmetric",
            "is_builtin",
            "color",
            "description",
            "in_use",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "is_builtin", "in_use", "created_at", "updated_at"]

    def validate(self, data):
        if self.instance is not None:
            # Names are what relations are stored under: only the labels, colour and description change after
            frozen = [
                f for f in ("key", "inverse_key", "is_symmetric") if f in data and data[f] != getattr(self.instance, f)
            ]
            if frozen:
                raise serializers.ValidationError({frozen[0]: "A relation type keeps its names and its direction"})
            return data
        workspace_id = self.context["workspace_id"]
        name = data["name"].strip()
        key = data.get("key") or slug(name)
        symmetric = data.get("is_symmetric")
        inverse_key = data.get("inverse_key")
        inverse_name = (data.get("inverse_name") or "").strip()
        if symmetric is None:
            symmetric = not inverse_key and not inverse_name
        if symmetric:
            if inverse_key and inverse_key != key:
                raise serializers.ValidationError({"inverse_key": "A symmetric type reads the same from both sides"})
            inverse_key, inverse_name = key, name
        else:
            inverse_key = inverse_key or slug(inverse_name)
            if not inverse_name:
                raise serializers.ValidationError({"inverse_name": "Name what the other work item is"})
        for field, value in (("key", key), ("inverse_key", inverse_key)):
            if not KEY.match(value or ""):
                raise serializers.ValidationError(
                    {field: "Lowercase letters, digits and underscores, starting with a letter"}
                )
            if name_taken(workspace_id, value):
                raise serializers.ValidationError({field: f'"{value}" is already a relation name of this workspace'})
        if inverse_key == key and not symmetric:
            raise serializers.ValidationError(
                {"inverse_key": "Name the inverse differently, or make the type symmetric"}
            )
        return {
            **data,
            "name": name,
            "key": key,
            "inverse_key": inverse_key,
            "inverse_name": inverse_name,
            "is_symmetric": symmetric,
        }
