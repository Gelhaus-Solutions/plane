# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

# Django imports
from django.db import models
from django.db.models import Q

from .base import BaseModel

# The built-in pairs (E12): the name a relation is stored under, and the name the other work item reads it by
BUILTIN_RELATION_TYPES = [
    {"key": "blocked_by", "inverse_key": "blocking", "name": "Blocked by", "inverse_name": "Blocking"},
    {"key": "relates_to", "inverse_key": "relates_to", "name": "Relates to", "inverse_name": "Relates to"},
    {"key": "duplicate", "inverse_key": "duplicate", "name": "Duplicate of", "inverse_name": "Duplicate of"},
    {"key": "start_before", "inverse_key": "start_after", "name": "Start before", "inverse_name": "Start after"},
    {"key": "finish_before", "inverse_key": "finish_after", "name": "Finish before", "inverse_name": "Finish after"},
    {"key": "implemented_by", "inverse_key": "implements", "name": "Implemented by", "inverse_name": "Implements"},
]


class IssueRelationType(BaseModel):
    """A kind of relation between two work items of a workspace (E12).

    A relation row reads one way: issue=A, related_issue=B, relation_type=key means A <key> B. The other work item
    reads it by inverse_key; a symmetric type reads the same from both sides. The built-in pairs are rows too,
    made on first use. Keys are the names the API, PQL and the activity feed use, so they never change.
    """

    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE, related_name="relation_types")
    key = models.CharField(max_length=40)
    inverse_key = models.CharField(max_length=40)
    name = models.CharField(max_length=255)
    inverse_name = models.CharField(max_length=255)
    is_symmetric = models.BooleanField(default=False)
    is_builtin = models.BooleanField(default=False)
    color = models.CharField(max_length=255, blank=True)
    description = models.TextField(blank=True)

    class Meta:
        verbose_name = "Issue Relation Type"
        verbose_name_plural = "Issue Relation Types"
        db_table = "issue_relation_types"
        ordering = ("created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "key"],
                condition=Q(deleted_at__isnull=True),
                name="relation_type_unique_key_when_deleted_at_null",
            ),
        ]

    def __str__(self):
        return f"{self.key} / {self.inverse_key}"
