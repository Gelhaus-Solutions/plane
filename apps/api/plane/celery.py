# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

# Python imports
import os
import logging

# Third party imports
from celery import Celery
from pythonjsonlogger.json import JsonFormatter
from celery.signals import after_setup_logger, after_setup_task_logger
from celery.schedules import crontab

# Module imports
from plane.settings.redis import redis_instance

# Set the default Django settings module for the 'celery' program.
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "plane.settings.production")

# Stamps a request's agent session into the tasks it queues (registers a publish signal)
import plane.utils.agent_session_context  # noqa: F401,E402

ri = redis_instance()

app = Celery("plane")

# Using a string here means the worker will not have to
# pickle the object when using Windows.
app.config_from_object("django.conf:settings", namespace="CELERY")

app.conf.beat_schedule = {
    # Intra day recurring jobs
    "check-every-five-minutes-to-send-email-notifications": {
        "task": "plane.bgtasks.email_notification_task.stack_email_notification",
        "schedule": crontab(minute="*/5"),  # Every 5 minutes
    },
    "check-every-five-minutes-to-sweep-agent-sessions": {
        "task": "plane.bgtasks.agent_session_task.sweep_agent_sessions",
        "schedule": crontab(minute="*/5"),  # Every 5 minutes
    },
    "check-every-minute-to-apply-agent-question-deadlines": {
        "task": "plane.bgtasks.agent_session_task.apply_question_deadlines",
        "schedule": crontab(minute="*"),  # Every minute: a deadline is a time of day people read
    },
    "check-every-five-minutes-to-unsnooze-intake-issues": {
        "task": "plane.bgtasks.issue_automation_task.unsnooze_expired_intake_issues",
        "schedule": crontab(minute="*/5"),  # Every 5 minutes
    },
    # Occurs once every day
    "check-every-day-to-delete-hard-delete": {
        "task": "plane.bgtasks.deletion_task.hard_delete",
        "schedule": crontab(hour=0, minute=0),  # UTC 00:00
    },
    "check-every-day-to-archive-and-close": {
        "task": "plane.bgtasks.issue_automation_task.archive_and_close_old_issues",
        "schedule": crontab(hour=1, minute=0),  # UTC 01:00
    },
    # The Features page's automations (D45)
    "check-every-hour-to-carry-over-ended-cycles": {
        "task": "plane.bgtasks.project_feature_task.carry_over_ended_cycles",
        "schedule": crontab(minute=10),  # Every hour
    },
    "check-every-day-to-archive-completed-cycles": {
        "task": "plane.bgtasks.project_feature_task.archive_completed_cycles",
        "schedule": crontab(hour=1, minute=10),  # UTC 01:10
    },
    "check-every-day-to-decline-stale-intake-requests": {
        "task": "plane.bgtasks.project_feature_task.decline_stale_intake_requests",
        "schedule": crontab(hour=1, minute=20),  # UTC 01:20
    },
    "check-every-day-to-delete_exporter_history": {
        "task": "plane.bgtasks.exporter_expired_task.delete_old_s3_link",
        "schedule": crontab(hour=1, minute=30),  # UTC 01:30
    },
    "check-every-day-to-delete-file-asset": {
        "task": "plane.bgtasks.file_asset_task.delete_unuploaded_file_asset",
        "schedule": crontab(hour=2, minute=0),  # UTC 02:00
    },
    "check-every-day-to-delete-api-logs": {
        "task": "plane.bgtasks.cleanup_task.delete_api_logs",
        "schedule": crontab(hour=2, minute=30),  # UTC 02:30
    },
    "check-every-day-to-delete-email-notification-logs": {
        "task": "plane.bgtasks.cleanup_task.delete_email_notification_logs",
        "schedule": crontab(hour=2, minute=45),  # UTC 02:45
    },
    "check-every-day-to-delete-email-deliveries": {
        "task": "plane.bgtasks.cleanup_task.delete_email_deliveries",
        "schedule": crontab(hour=2, minute=50),  # UTC 02:50
    },
    "check-every-day-to-delete-page-versions": {
        "task": "plane.bgtasks.cleanup_task.delete_page_versions",
        "schedule": crontab(hour=3, minute=0),  # UTC 03:00
    },
    "check-every-day-to-delete-issue-description-versions": {
        "task": "plane.bgtasks.cleanup_task.delete_issue_description_versions",
        "schedule": crontab(hour=3, minute=15),  # UTC 03:15
    },
    "check-every-day-to-delete-webhook-logs": {
        "task": "plane.bgtasks.cleanup_task.delete_webhook_logs",
        "schedule": crontab(hour=3, minute=30),  # UTC 03:30
    },
    "check-every-day-to-delete-ended-agent-sessions": {
        "task": "plane.bgtasks.cleanup_task.delete_ended_agent_sessions",
        "schedule": crontab(hour=3, minute=40),  # UTC 03:40
    },
    "check-every-day-to-delete-exporter-history": {
        "task": "plane.bgtasks.exporter_expired_task.delete_old_s3_link",
        "schedule": crontab(hour=3, minute=45),  # UTC 03:45
    },
    "check-every-day-to-prune-audit-events": {
        "task": "plane.bgtasks.cleanup_task.prune_audit_events",
        "schedule": crontab(hour=3, minute=50),  # UTC 03:50
    },
    "check-every-day-to-build-code-link-digests": {
        "task": "plane.bgtasks.code_link_task.build_code_link_digests",
        "schedule": crontab(hour=6, minute=0),  # UTC 06:00
    },
}


# Setup logging
@after_setup_logger.connect
def setup_loggers(logger, *args, **kwargs):
    formatter = JsonFormatter('"%(levelname)s %(asctime)s %(module)s %(name)s %(message)s')
    handler = logging.StreamHandler()
    handler.setFormatter(fmt=formatter)
    logger.addHandler(handler)


@after_setup_task_logger.connect
def setup_task_loggers(logger, *args, **kwargs):
    formatter = JsonFormatter('"%(levelname)s %(asctime)s %(module)s %(name)s %(message)s')
    handler = logging.StreamHandler()
    handler.setFormatter(fmt=formatter)
    logger.addHandler(handler)


# Load task modules from all registered Django app configs.
app.autodiscover_tasks()

app.conf.beat_scheduler = "django_celery_beat.schedulers.DatabaseScheduler"
