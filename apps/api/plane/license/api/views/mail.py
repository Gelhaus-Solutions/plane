# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""God mode: what mail went out, what failed and why."""

from datetime import timedelta

from django.conf import settings
from django.db.models import Aggregate, Count, DurationField, ExpressionWrapper, F
from django.db.models.functions import Lower
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.response import Response

from plane.db.models import EmailDelivery, User
from plane.utils.mail import MAIL_TASK, mail_settings, retry_window_seconds, short_reason

from .base import BaseAPIView

PAGE_SIZE = 50
FIELDS = ("id", "kind", "recipient", "subject", "status", "attempts", "last_error", "sent_at", "created_at")


class Median(Aggregate):
    function = "percentile_cont"
    template = "%(function)s(0.5) WITHIN GROUP (ORDER BY %(expressions)s)"


def by_status(queryset):
    counts = dict(queryset.order_by().values_list("status").annotate(count=Count("id")))
    return {choice: counts.get(choice, 0) for choice in EmailDelivery.Status.values}


def median_seconds(queryset):
    took = ExpressionWrapper(F("sent_at") - F("created_at"), output_field=DurationField())
    median = queryset.filter(status=EmailDelivery.Status.SENT, sent_at__isnull=False).aggregate(
        median=Median(took, output_field=DurationField())
    )["median"]
    return round(median.total_seconds(), 1) if median is not None else None


def recipient_users(recipients):
    """The people behind the addresses, so the log can name them."""
    users = (
        User.objects.annotate(address=Lower("email"))
        .filter(address__in={r.lower() for r in recipients})
        .select_related("avatar_asset")
    )
    return {
        user.address: {
            "display_name": user.full_name or user.display_name,
            "avatar_url": user.avatar_url,
        }
        for user in users
    }


class InstanceEmailDeliveryEndpoint(BaseAPIView):
    def get(self, request):
        deliveries = EmailDelivery.objects.all()
        kind = request.GET.get("kind")
        if kind:
            deliveries = deliveries.filter(kind=kind)
        # The counts beside the status filter are for the chosen kind, whatever status is chosen
        totals = by_status(deliveries)

        status_filter = request.GET.get("status")
        if status_filter:
            deliveries = deliveries.filter(status=status_filter)
        before = request.GET.get("before")
        if before:
            try:
                cursor = parse_datetime(before)
            except ValueError:
                cursor = None
            if cursor is None:
                return Response({"error": "before must be a date and time"}, status=status.HTTP_400_BAD_REQUEST)
            deliveries = deliveries.filter(created_at__lt=cursor)

        rows = list(deliveries.values(*FIELDS)[: PAGE_SIZE + 1])
        next_before = rows[PAGE_SIZE - 1]["created_at"] if len(rows) > PAGE_SIZE else None
        rows = rows[:PAGE_SIZE]
        users = recipient_users([row["recipient"] for row in rows])
        for row in rows:
            row["reason"] = short_reason(row["last_error"])
            row["recipient_user"] = users.get(row["recipient"].lower())

        last_day = EmailDelivery.objects.filter(created_at__gte=timezone.now() - timedelta(hours=24))
        last_test = EmailDelivery.objects.filter(kind="test").values("status", "created_at", "last_error").first()
        if last_test:
            last_test["reason"] = short_reason(last_test.pop("last_error"))
        last_failure = last_day.filter(status=EmailDelivery.Status.FAILED).values_list("last_error", flat=True).first()
        mail = mail_settings()
        return Response(
            {
                "configured": bool(mail.host),
                "sender": mail.sender,
                "retention_days": settings.EMAIL_LOG_RETENTION_DAYS,
                "max_tries": MAIL_TASK["max_retries"] + 1,
                "retry_window_seconds": retry_window_seconds(),
                "last_24_hours": by_status(last_day),
                "median_seconds": median_seconds(last_day),
                "last_failure": short_reason(last_failure) if last_failure is not None else None,
                "totals": totals,
                "kinds": list(EmailDelivery.objects.order_by("kind").values_list("kind", flat=True).distinct()),
                "last_test": last_test,
                "results": rows,
                "next_before": next_before,
            },
            status=status.HTTP_200_OK,
        )
