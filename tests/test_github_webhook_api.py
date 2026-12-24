"""Tests for the asynchronous GitHub webhook API endpoint."""

from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import BackgroundTasks

import app.api.github_webhook as webhook_api
from app.models.github import WebhookVerification


def make_verification(**overrides):
    """Build a verified GitHub push event for endpoint tests."""
    data = {
        "event_name": "push",
        "delivery_id": "api-test-delivery-001",
        "repository": "owner/test-repo",
        "ref": "refs/heads/main",
        "branch": "main",
        "commit_sha": "abc123",
        "ignored_reason": None,
        "allowed_branches": ["main"],
    }
    data.update(overrides)
    return WebhookVerification(**data)


@pytest.mark.anyio
async def test_valid_webhook_is_acknowledged_and_queued():
    """A valid webhook should be acknowledged without inline processing."""
    verification = make_verification()
    background_tasks = BackgroundTasks()

    response = await webhook_api.receive_github_webhook(
        background_tasks=background_tasks,
        verification=verification,
    )

    assert response.status == "accepted"
    assert response.delivery_id == verification.delivery_id
    assert response.repository == verification.repository
    assert response.branch == verification.branch

    assert len(background_tasks.tasks) == 1

    scheduled_task = background_tasks.tasks[0]
    assert scheduled_task.func is webhook_api._process_webhook_in_background
    assert scheduled_task.args[0] == verification
    assert scheduled_task.args[0] is not verification


@pytest.mark.anyio
async def test_ignored_webhook_is_not_queued():
    """Ignored events should return immediately without background work."""
    verification = make_verification(
        ignored_reason="branch_not_configured",
    )
    background_tasks = BackgroundTasks()

    response = await webhook_api.receive_github_webhook(
        background_tasks=background_tasks,
        verification=verification,
    )

    assert response.status == "ignored"
    assert response.reason == "branch_not_configured"
    assert response.delivery_id == verification.delivery_id
    assert len(background_tasks.tasks) == 0


@pytest.mark.anyio
async def test_background_processing_uses_its_own_database_session(monkeypatch):
    """Background processing should create and close an independent session."""
    verification = make_verification()

    database_session = AsyncMock()
    session_context = AsyncMock()
    session_context.__aenter__.return_value = database_session

    session_factory = Mock(return_value=session_context)
    repository = Mock()
    github_client = Mock()
    ollama_client = Mock()
    review_service = Mock()
    webhook_service = Mock()
    webhook_service.process_webhook = AsyncMock()

    monkeypatch.setattr(webhook_api, "AsyncSessionLocal", session_factory)
    monkeypatch.setattr(webhook_api, "ReviewRepository", Mock(return_value=repository))
    monkeypatch.setattr(webhook_api, "GitHubClient", github_client)
    monkeypatch.setattr(webhook_api, "OllamaClient", Mock(return_value=ollama_client))
    monkeypatch.setattr(webhook_api, "ReviewService", Mock(return_value=review_service))
    monkeypatch.setattr(
        webhook_api, "WebhookService", Mock(return_value=webhook_service)
    )

    await webhook_api._process_webhook_in_background(verification)

    session_factory.assert_called_once_with()
    session_context.__aenter__.assert_awaited_once()
    session_context.__aexit__.assert_awaited_once()

    webhook_service.process_webhook.assert_awaited_once_with(verification)
