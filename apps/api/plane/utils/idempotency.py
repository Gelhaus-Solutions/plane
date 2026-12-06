# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Idempotency-Key on creates (E31): a retry of the same request gets the first answer instead of a second item.

The key is scoped to the workspace and the caller. The same key with another method, path or body is refused (422);
a retry while the first request still runs is told to wait (409). Only a successful answer is kept, so a request that
failed can be corrected and sent again under the same key. Answers are kept for a day.
"""

import hashlib
import json
from datetime import timedelta
from functools import wraps

from django.core.serializers.json import DjangoJSONEncoder
from django.db import IntegrityError
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from plane.db.models import IDEMPOTENCY_TTL_HOURS, IdempotencyKey, Workspace

HEADER = "Idempotency-Key"
REPLAYED = "Idempotent-Replayed"
MAX_KEY_LENGTH = 255


def fingerprint(request):
    data = request.data.dict() if hasattr(request.data, "dict") else request.data
    body = json.dumps(data, sort_keys=True, default=str)
    return hashlib.sha256(f"{request.method} {request.path}\n{body}".encode()).hexdigest()


def _refusal(code, message, http_status):
    return Response({"error": message, "code": code}, status=http_status)


def idempotent(view):
    """Wrap a create method of a view (``self, request, slug, ...``)."""

    @wraps(view)
    def wrapper(self, request, *args, **kwargs):
        key = request.headers.get(HEADER)
        if not key:
            return view(self, request, *args, **kwargs)
        key = key.strip()
        if not key or len(key) > MAX_KEY_LENGTH:
            return _refusal(
                "idempotency_key_invalid",
                f"{HEADER} is 1 to {MAX_KEY_LENGTH} characters",
                status.HTTP_400_BAD_REQUEST,
            )
        workspace_id = Workspace.objects.filter(slug=kwargs.get("slug")).values_list("id", flat=True).first()
        if workspace_id is None:
            return view(self, request, *args, **kwargs)

        digest = fingerprint(request)
        scope = {"workspace_id": workspace_id, "user_id": request.user.id, "key": key}
        record, created = _reserve(scope, digest)
        if not created:
            if record.fingerprint != digest:
                return _refusal(
                    "idempotency_key_reused",
                    f"{HEADER} was used for a different request; send a new key for a new request",
                    status.HTTP_422_UNPROCESSABLE_ENTITY,
                )
            if record.status_code is None:
                return _refusal(
                    "idempotency_key_in_flight",
                    "A request with this key is still running; retry in a moment",
                    status.HTTP_409_CONFLICT,
                )
            replay = Response(record.response, status=record.status_code)
            replay[REPLAYED] = "true"
            return replay

        try:
            response = view(self, request, *args, **kwargs)
        except BaseException:
            record.delete()
            raise
        if 200 <= response.status_code < 300:
            record.status_code = response.status_code
            record.response = json.loads(json.dumps(response.data, cls=DjangoJSONEncoder))
            record.save(update_fields=["status_code", "response"])
        else:
            record.delete()
        return response

    return wrapper


def _reserve(scope, digest):
    """The key's row and whether this call made it; a row past its day is replaced."""
    IdempotencyKey.objects.filter(**scope, created_at__lt=expiry()).delete()
    for _ in range(2):
        try:
            return IdempotencyKey.objects.get_or_create(**scope, defaults={"fingerprint": digest})
        except IntegrityError:
            # lost a race to another request with the same key: read the winner
            continue
    return IdempotencyKey.objects.get(**scope), False


def expiry():
    """Rows created before this are past their day."""
    return timezone.now() - timedelta(hours=IDEMPOTENCY_TTL_HOURS)
