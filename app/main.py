"""Application entry point and lifecycle management for Checkmate."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.github_webhook import router as github_webhook_router
from app.api.health import router as health_router
from app.config.settings import APP_NAME
from app.database.session import engine
from app.observability.logging_config import (
    DeliveryContextMiddleware,
    configure_logging,
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application resources during startup and shutdown."""

    configure_logging()
    logger.info("Starting Checkmate application...")

    try:
        logger.info("Checkmate application started. Database engine is ready.")
        yield
    finally:
        logger.info("Shutting down Checkmate application...")
        await engine.dispose()
        logger.info("Database engine connections disposed.")


app = FastAPI(
    title=APP_NAME,
    description="Webhook-driven code review using GitHub, FastAPI, and Ollama.",
    version="0.2.0",
    lifespan=lifespan,
)

# Attach the GitHub delivery ID to logs throughout each request.
app.add_middleware(DeliveryContextMiddleware)

# Register application endpoints.
app.include_router(health_router)
app.include_router(github_webhook_router)
