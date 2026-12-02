"""Structured logging and request correlation for Checkmate."""

import json
import logging
import logging.config
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any

delivery_id_context: ContextVar[str | None] = ContextVar(
    "delivery_id",
    default=None,
)


class DeliveryContextFilter(logging.Filter):
    """Attach the current GitHub delivery ID to each log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.delivery_id = delivery_id_context.get()
        return True


class JSONFormatter(logging.Formatter):
    """Format log records as one JSON object per line."""

    def format(self, record: logging.LogRecord) -> str:
        log_data: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(
                record.created,
                tz=timezone.utc,
            ).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "delivery_id": getattr(record, "delivery_id", None),
        }

        if record.exc_info:
            log_data["exception"] = self.formatException(record.exc_info)

        return json.dumps(log_data, ensure_ascii=False)


class DeliveryContextMiddleware:
    """Propagate the GitHub delivery ID through an ASGI request."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        raw_delivery_id = headers.get(b"x-github-delivery")

        delivery_id = (
            raw_delivery_id.decode("utf-8", errors="replace")
            if raw_delivery_id
            else None
        )

        token = delivery_id_context.set(delivery_id)

        try:
            await self.app(scope, receive, send)
        finally:
            delivery_id_context.reset(token)


def configure_logging() -> None:
    """Configure application-wide JSON logging."""

    handler = logging.StreamHandler()
    handler.setFormatter(JSONFormatter())
    handler.addFilter(DeliveryContextFilter())

    logging.basicConfig(
        level=logging.INFO,
        handlers=[handler],
        force=True,
    )
