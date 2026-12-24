"""
GitHub webhook API endpoints.

Authenticate incoming webhooks and acknowledge valid push events promptly.
Long-running review work is handled by a background task with its own
database session.
"""

import logging

from fastapi import APIRouter, BackgroundTasks, Depends

from app.database.session import AsyncSessionLocal
from app.dependencies.github import verify_github_webhook
from app.models.github import GitHubWebhookResponse, WebhookVerification
from app.repositories import ReviewRepository
from app.services.github_service import GitHubClient
from app.services.ollama_service import OllamaClient
from app.services.review_service import ReviewService
from app.services.webhook_service import WebhookService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhooks", tags=["github"])


async def _process_webhook_in_background(
    verification: WebhookVerification,
) -> None:
    """Process a verified webhook using an independent database session."""

    try:
        async with AsyncSessionLocal() as db:
            webhook_service = WebhookService(
                review_repository=ReviewRepository(db),
                github_client_factory=GitHubClient,
                review_service=ReviewService(
                    ollama_client=OllamaClient(),
                ),
            )

            await webhook_service.process_webhook(verification)

    except Exception:
        logger.exception(
            "Background webhook processing failed: delivery=%s",
            verification.delivery_id,
        )


@router.post(
    "/github",
    response_model=GitHubWebhookResponse,
)
async def receive_github_webhook(
    background_tasks: BackgroundTasks,
    verification: WebhookVerification = Depends(verify_github_webhook),
) -> GitHubWebhookResponse:
    """
    Acknowledge verified GitHub push events without waiting for AI reviews.

    Ignored events retain their immediate response. Other verified events
    are processed after the HTTP response has been sent.
    """

    if verification.ignored_reason:
        logger.info(
            "Ignoring GitHub webhook: delivery=%s reason=%s",
            verification.delivery_id,
            verification.ignored_reason,
        )

        return GitHubWebhookResponse(
            status="ignored",
            reason=verification.ignored_reason,
            event=verification.event_name,
            delivery_id=verification.delivery_id,
            repository=verification.repository,
            ref=verification.ref,
            branch=verification.branch,
            allowed_branches=(
                verification.allowed_branches if verification.allowed_branches else None
            ),
        )

    background_tasks.add_task(
        _process_webhook_in_background,
        verification.model_copy(deep=True),
    )

    logger.info(
        "Webhook acknowledged; background review scheduled: "
        "delivery=%s repository=%s branch=%s commit=%s",
        verification.delivery_id,
        verification.repository,
        verification.branch,
        verification.commit_sha,
    )

    return GitHubWebhookResponse(
        status="accepted",
        message="Webhook received. Review processing has been queued.",
        delivery_id=verification.delivery_id,
        repository=verification.repository,
        branch=verification.branch,
        commit=verification.commit_sha,
    )
