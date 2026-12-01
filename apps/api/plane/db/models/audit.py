# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The audit log (E14): one row per thing that happened, written once and never changed.

Rows name the workspace, actor and agent session by id, without foreign keys, so deleting any of them changes no
row. The database refuses an update, and a delete of a row younger than the retention (365 days, Q8); the model and
its queryset refuse both before they reach it.
"""

import uuid

from django.db import models

AUDIT_RETENTION_DAYS = 365


class AuditEventImmutable(Exception):
    pass


class AuditEventQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise AuditEventImmutable("Audit events are never changed")

    def delete(self):
        raise AuditEventImmutable("Audit events are only pruned after the retention")


class AuditEvent(models.Model):
    class ActorKind(models.TextChoices):
        HUMAN = "human", "Human"
        BOT = "bot", "Bot"
        SYSTEM = "system", "System"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    workspace_id = models.UUIDField(null=True, blank=True)
    actor_id = models.UUIDField(null=True, blank=True)
    actor_kind = models.CharField(max_length=8, choices=ActorKind.choices)
    # the actor's email or name as it was, so the row still reads once the user is gone
    actor_label = models.CharField(max_length=255, blank=True)
    agent_session_id = models.UUIDField(null=True, blank=True)
    action = models.CharField(max_length=64)
    target_type = models.CharField(max_length=64, blank=True)
    target_id = models.CharField(max_length=64, blank=True)
    target_label = models.CharField(max_length=255, blank=True)
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True)

    objects = AuditEventQuerySet.as_manager()

    class Meta:
        verbose_name = "Audit Event"
        verbose_name_plural = "Audit Events"
        db_table = "audit_events"
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=["workspace_id", "-created_at"], name="audit_event_workspace_idx"),
            models.Index(fields=["action", "-created_at"], name="audit_event_action_idx"),
            models.Index(fields=["created_at"], name="audit_event_created_idx"),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise AuditEventImmutable("Audit events are never changed")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise AuditEventImmutable("Audit events are only pruned after the retention")

    def __str__(self):
        return f"{self.action} {self.target_type} {self.target_id}".strip()
