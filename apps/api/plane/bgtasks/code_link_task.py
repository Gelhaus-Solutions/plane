# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import logging
from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from plane.db.models import GithubWebhookDelivery
from plane.utils import code_link, code_link_drift
from plane.utils.exception_logger import log_exception

logger = logging.getLogger("plane.worker")

DELIVERY_RETENTION_DAYS = 30


@shared_task
def process_github_event(event, payload):
    """Apply one signed delivery from the GitHub App."""
    try:
        outcome = code_link.handle(event, payload)
        logger.info("github event handled", extra={"event": event, "outcome": outcome})
    except Exception as error:
        log_exception(error)


@shared_task
def build_code_link_digests():
    """Once a day: each workspace with the GitHub App linked gets its drift digest; old delivery ids are forgotten."""
    built = 0
    for workspace in code_link_drift.workspaces_with_code_link():
        try:
            code_link_drift.build_digest(workspace)
            built += 1
        except Exception as error:
            log_exception(error)
    cutoff = timezone.now() - timedelta(days=DELIVERY_RETENTION_DAYS)
    GithubWebhookDelivery.objects.filter(received_at__lt=cutoff).delete()
    logger.info("code link digests built", extra={"count": built})
