"""Tests for structured logging and webhook delivery correlation."""

import asyncio
import json
import logging
import sys

from app.observability.logging_config import (
    DeliveryContextFilter,
    DeliveryContextMiddleware,
    JSONFormatter,
    delivery_id_context,
)


def test_json_formatter_outputs_structured_log_record():
    """Verify that log records are formatted as structured JSON."""

    record = logging.LogRecord(
        name="app.services.webhook_service",
        level=logging.INFO,
        pathname="webhook_service.py",
        lineno=10,
        msg="Webhook accepted",
        args=(),
        exc_info=None,
    )
    record.delivery_id = "delivery-123"

    formatted = JSONFormatter().format(record)
    payload = json.loads(formatted)

    assert payload["level"] == "INFO"
    assert payload["logger"] == "app.services.webhook_service"
    assert payload["message"] == "Webhook accepted"
    assert payload["delivery_id"] == "delivery-123"
    assert "timestamp" in payload


def test_delivery_context_filter_attaches_delivery_id():
    """Verify that the logging filter adds the current delivery ID."""

    token = delivery_id_context.set("delivery-456")

    try:
        record = logging.LogRecord(
            name="app.test",
            level=logging.INFO,
            pathname="test_logging_config.py",
            lineno=1,
            msg="Test message",
            args=(),
            exc_info=None,
        )

        log_filter = DeliveryContextFilter()

        assert log_filter.filter(record) is True
        assert record.delivery_id == "delivery-456"
    finally:
        delivery_id_context.reset(token)


def test_delivery_context_middleware_propagates_and_resets_delivery_id():
    """Verify delivery ID propagation and cleanup after an HTTP request."""

    captured_delivery_ids = []

    async def downstream_app(scope, receive, send):
        captured_delivery_ids.append(delivery_id_context.get())

    middleware = DeliveryContextMiddleware(downstream_app)

    scope = {
        "type": "http",
        "headers": [
            (b"x-github-delivery", b"delivery-789"),
        ],
    }

    asyncio.run(middleware(scope, None, None))

    assert captured_delivery_ids == ["delivery-789"]
    assert delivery_id_context.get() is None


def test_json_formatter_includes_exception_details():
    """Verify that exception tracebacks are included in JSON logs."""

    try:
        raise ValueError("Example logging failure")
    except ValueError:
        exception_info = sys.exc_info()

    record = logging.LogRecord(
        name="app.test",
        level=logging.ERROR,
        pathname="test_logging_config.py",
        lineno=1,
        msg="An operation failed",
        args=(),
        exc_info=exception_info,
    )
    record.delivery_id = "delivery-error"

    payload = json.loads(JSONFormatter().format(record))

    assert payload["level"] == "ERROR"
    assert payload["message"] == "An operation failed"
    assert payload["delivery_id"] == "delivery-error"
    assert "ValueError" in payload["exception"]
    assert "Example logging failure" in payload["exception"]
