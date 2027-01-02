# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Writing the audit log (E14): ``record()`` adds one event, with the actor, agent session, IP and user agent of the
request it is called in."""

import csv
import ipaddress
import json
import uuid
from datetime import datetime

from crum import get_current_request
from django.core.serializers.json import DjangoJSONEncoder
from django.db.models import Q
from django.http import HttpResponse
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

from plane.db.models import AuditEvent
from plane.utils.agent_session_context import active_session_id
from plane.utils.audit_export import export
from plane.utils.exception_logger import log_exception
from plane.utils.ip_address import get_client_ip

LABEL_LIMIT = 255
USER_AGENT_LIMIT = 1000


def _actor_kind(actor):
    if actor is None:
        return AuditEvent.ActorKind.SYSTEM
    return AuditEvent.ActorKind.BOT if getattr(actor, "is_bot", False) else AuditEvent.ActorKind.HUMAN


def _ip(request):
    """The client's address, or None when what the request carries is not one."""
    if request is None:
        return None
    try:
        return str(ipaddress.ip_address((get_client_ip(request) or "").strip()))
    except ValueError:
        return None


def _plain(value):
    """Ids, dates and decimals as JSON keeps them."""
    return None if value is None else json.loads(json.dumps(value, cls=DjangoJSONEncoder))


def _request_user(request):
    user = getattr(request, "user", None) if request is not None else None
    return user if user is not None and getattr(user, "is_authenticated", False) else None


def record(
    action,
    *,
    actor=None,
    workspace_id=None,
    target=None,
    target_type="",
    target_label="",
    before=None,
    after=None,
    request=None,
):
    """Add one audit event and return it.

    ``request`` defaults to the one being served, ``actor`` to its user; with neither, the event is the system's.
    ``target`` is a model instance; its class names ``target_type`` unless one is given. ``before`` and ``after`` hold
    what changed, never a secret.
    """
    request = request or get_current_request()
    actor = actor or _request_user(request)
    meta = getattr(request, "META", {}) if request is not None else {}
    event = AuditEvent.objects.create(
        workspace_id=workspace_id,
        actor_id=getattr(actor, "id", None),
        actor_kind=_actor_kind(actor),
        actor_label=((getattr(actor, "email", "") or getattr(actor, "display_name", "")) if actor else "")[
            :LABEL_LIMIT
        ],
        agent_session_id=active_session_id(),
        action=action,
        target_type=target_type or (type(target).__name__ if target is not None else ""),
        target_id=str(target.pk) if target is not None else "",
        target_label=str(target_label)[:LABEL_LIMIT],
        before=_plain(before),
        after=_plain(after),
        ip=_ip(request),
        user_agent=meta.get("HTTP_USER_AGENT", "")[:USER_AGENT_LIMIT],
    )
    try:
        export(event)
    except Exception as error:
        # the row is the record; a collector that is down must not undo the action
        log_exception(error)
    return event


def record_changes(action, *, before, after, **event):
    """Add an event that holds only the fields that changed, and none when nothing did."""
    changed = [name for name in after if before[name] != after[name]]
    if not changed:
        return None
    return record(
        action,
        before={name: before[name] for name in changed},
        after={name: after[name] for name in changed},
        **event,
    )


PROJECT_FIELDS = ("name", "identifier", "network", "guest_view_all_features")


def project_values(project):
    """What decides who sees a project and how it is called, for ``before`` and ``after``."""
    return {name: getattr(project, name) for name in PROJECT_FIELDS}


def project_event(project):
    """The keywords of ``record()`` for an event about a project."""
    return {
        "workspace_id": project.workspace_id,
        "target": project,
        "target_label": f"{project.identifier} {project.name}",
    }


def record_project_created(project):
    """The lead is named because creating the project also makes them a member of it."""
    lead = str(project.project_lead_id) if project.project_lead_id else None
    record("project.created", after={**project_values(project), "project_lead": lead}, **project_event(project))


# ------------------------------------------------------------------ reading it back

FILTERS = {
    "actor_id": "actor_id",
    "workspace_id": "workspace_id",
    "agent_session_id": "agent_session_id",
    "target_type": "target_type",
    "target_id": "target_id",
}
CSV_LIMIT = 10000
CSV_COLUMNS = (
    "created_at",
    "action",
    "actor_kind",
    "actor_label",
    "actor_id",
    "agent_session_id",
    "workspace_id",
    "target_type",
    "target_id",
    "target_label",
    "ip",
    "user_agent",
    "before",
    "after",
)


class AuditFilterError(ValueError):
    pass


def _moment(name, value):
    moment = parse_datetime(value)
    if moment is None:
        day = parse_date(value)
        if day is None:
            raise AuditFilterError(f"{name} takes an ISO date or date-time")
        moment = datetime(day.year, day.month, day.day)
    return timezone.make_aware(moment) if timezone.is_naive(moment) else moment


def filter_events(events, params):
    """Narrow events by ?action= (one or several, comma separated; ``token.*`` for a family), actor_id, workspace_id,
    agent_session_id, target_type, target_id, since and until."""
    actions = [action.strip() for action in params.get("action", "").split(",") if action.strip()]
    if actions:
        wanted = Q()
        for action in actions:
            wanted |= Q(action__startswith=action[:-1]) if action.endswith("*") else Q(action=action)
        events = events.filter(wanted)
    for name, field in FILTERS.items():
        value = params.get(name)
        if not value:
            continue
        if name.endswith("_id") and name != "target_id":
            try:
                value = uuid.UUID(value)
            except ValueError:
                raise AuditFilterError(f"{name} takes an id")
        events = events.filter(**{field: value})
    if params.get("since"):
        events = events.filter(created_at__gte=_moment("since", params["since"]))
    if params.get("until"):
        events = events.filter(created_at__lt=_moment("until", params["until"]))
    return events


def event_row(event):
    return {
        "id": str(event.id),
        "created_at": event.created_at,
        "action": event.action,
        "actor": {
            "id": str(event.actor_id) if event.actor_id else None,
            "kind": event.actor_kind,
            "label": event.actor_label,
        },
        "agent_session_id": str(event.agent_session_id) if event.agent_session_id else None,
        "workspace_id": str(event.workspace_id) if event.workspace_id else None,
        "target": {"type": event.target_type, "id": event.target_id, "label": event.target_label},
        "before": event.before,
        "after": event.after,
        "ip": event.ip,
        "user_agent": event.user_agent,
    }


def csv_response(events, filename):
    """The events as CSV, newest first, at most CSV_LIMIT rows."""
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    writer = csv.writer(response)
    writer.writerow(CSV_COLUMNS)
    for event in events[:CSV_LIMIT]:
        row = []
        for column in CSV_COLUMNS:
            value = getattr(event, column)
            row.append(_cell(json.dumps(value) if column in ("before", "after") and value is not None else value))
        writer.writerow(row)
    return response


def _cell(value):
    """A text cell a spreadsheet would read as a formula (a user agent, a label) is kept as text."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value
