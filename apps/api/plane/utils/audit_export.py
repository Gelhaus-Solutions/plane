# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The audit log as OTLP logs (E14, Q8): each event also goes to the collector at OTLP_ENDPOINT when one is set, and
nowhere when it is not."""

import json
import threading

from plane.utils.otlp_endpoints import get_otlp_endpoint, grpc_endpoint_from_url

_lock = threading.Lock()
_state = {"endpoint": None, "logger": None}


def _audit_logger():
    endpoint = get_otlp_endpoint()
    if endpoint is None:
        return None
    with _lock:
        if _state["logger"] is None or _state["endpoint"] != endpoint:
            from opentelemetry.exporter.otlp.proto.grpc._log_exporter import OTLPLogExporter
            from opentelemetry.sdk._logs import LoggerProvider
            from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
            from opentelemetry.sdk.resources import Resource

            provider = LoggerProvider(resource=Resource.create({"service.name": "plane"}))
            exporter = OTLPLogExporter(
                endpoint=grpc_endpoint_from_url(endpoint), insecure=not endpoint.startswith("https://")
            )
            provider.add_log_record_processor(BatchLogRecordProcessor(exporter))
            _state.update(endpoint=endpoint, logger=provider.get_logger("plane.audit"))
        return _state["logger"]


def attributes(event):
    """The event's fields as OTLP attributes; before and after as JSON text, empty ones left out."""
    values = {
        "plane.audit.id": str(event.id),
        "plane.workspace.id": str(event.workspace_id) if event.workspace_id else None,
        "plane.actor.id": str(event.actor_id) if event.actor_id else None,
        "plane.actor.kind": event.actor_kind,
        "plane.actor.label": event.actor_label,
        "plane.agent_session.id": str(event.agent_session_id) if event.agent_session_id else None,
        "plane.target.type": event.target_type,
        "plane.target.id": event.target_id,
        "plane.target.label": event.target_label,
        "plane.before": json.dumps(event.before) if event.before is not None else None,
        "plane.after": json.dumps(event.after) if event.after is not None else None,
        "client.address": event.ip,
        "user_agent.original": event.user_agent,
    }
    return {key: value for key, value in values.items() if value}


def export(event):
    logger = _audit_logger()
    if logger is None:
        return
    from opentelemetry._logs import SeverityNumber

    logger.emit(
        timestamp=int(event.created_at.timestamp() * 1_000_000_000),
        severity_number=SeverityNumber.INFO,
        severity_text="INFO",
        body=event.action,
        event_name=event.action,
        attributes=attributes(event),
    )
