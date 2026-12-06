# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The answer to a write that came with an Idempotency-Key (E31), kept for a day so a retry gets the same answer
instead of a second write. A row is reserved before the write runs (``status_code`` empty) and completed after."""

import uuid

from django.db import models

IDEMPOTENCY_TTL_HOURS = 24


class IdempotencyKey(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    workspace_id = models.UUIDField()
    user_id = models.UUIDField()
    key = models.CharField(max_length=255)
    # method, path and body of the request that used the key: a retry must be the same request
    fingerprint = models.CharField(max_length=64)
    status_code = models.PositiveSmallIntegerField(null=True, blank=True)
    response = models.JSONField(null=True, blank=True)

    class Meta:
        db_table = "idempotency_keys"
        constraints = [
            models.UniqueConstraint(fields=["workspace_id", "user_id", "key"], name="idempotency_key_unique_per_user")
        ]
        indexes = [models.Index(fields=["created_at"], name="idempotency_key_created_idx")]
