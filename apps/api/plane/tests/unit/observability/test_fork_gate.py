# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Nothing leaves an instance unless OTLP_ENDPOINT is set, whatever the OTEL_* settings say."""

import pytest

from plane.observability import setup as otel_setup
from plane.observability.logging import extend_logging_config, is_log_export_active, is_otel_active


@pytest.mark.unit
@pytest.mark.parametrize("otlp_endpoint", [None, "", "  "])
def test_no_exporter_without_otlp_endpoint(monkeypatch, otlp_endpoint):
    monkeypatch.setenv("OTEL_ENABLED", "1")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://collector:4317")
    if otlp_endpoint is None:
        monkeypatch.delenv("OTLP_ENDPOINT")
    else:
        monkeypatch.setenv("OTLP_ENDPOINT", otlp_endpoint)

    otel_setup.configure_otel()
    otel_setup.init_process_providers()

    assert otel_setup._CONFIGURED is False
    assert (otel_setup._TRACER_PROVIDER, otel_setup._METER_PROVIDER, otel_setup._LOGGER_PROVIDER) == (None, None, None)
    assert not is_otel_active() and not is_log_export_active()

    config = {"handlers": {"console": {}}, "loggers": {}, "formatters": {"json": {"fmt": "x"}}}
    extend_logging_config(config)
    assert config == {"handlers": {"console": {}}, "loggers": {}, "formatters": {"json": {"fmt": "x"}}}
