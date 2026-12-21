"""Unit tests for Checkmate's webhook orchestration service.

These tests verify webhook processing without making external GitHub
or Ollama requests. External dependencies are mocked at the service boundary.
"""

from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy.ext.asyncio import (
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool

import app.services.webhook_service as webhook_service_module
from app.database.base import Base
from app.models.github import WebhookVerification
from app.repositories.review_repository import (
    DuplicateDeliveryError,
    ReviewRepository,
)
from app.services.ollama_service import OllamaClient
from app.services.review_service import ReviewService
from app.services.webhook_service import (
    WebhookProcessingError,
    WebhookService,
)


def make_verification(**overrides):
    """Create a valid webhook verification fixture."""
    data = {
        "event_name": "push",
        "delivery_id": "test-delivery-001",
        "repository": "owner/test-repo",
        "ref": "refs/heads/main",
        "branch": "main",
        "commit_sha": "abc123",
        "ignored_reason": None,
        "allowed_branches": ["main"],
    }
    data.update(overrides)
    return WebhookVerification(**data)


def make_commit_response():
    """Create a minimal GitHub commit response for service testing."""
    return {
        "repository": "owner/test-repo",
        "commit": "abc123",
        "message": "Add sample feature",
        "files": [
            {
                "path": "app.py",
                "status": "modified",
                "additions": 5,
                "deletions": 2,
                "changes": 7,
                "patch": "@@ -1 +1 @@",
                "content": "print('Checkmate')",
            }
        ],
    }


def make_github_context(commit_response):
    """Create a mocked asynchronous GitHub client context manager."""
    github_client = AsyncMock()
    github_client.fetch_commit = AsyncMock(return_value=commit_response)

    github_context = AsyncMock()
    github_context.__aenter__.return_value = github_client

    return github_context, github_client


def make_webhook_service(db_session):
    """Build the webhook service with injected test dependencies."""
    return WebhookService(
        review_repository=ReviewRepository(db_session),
        github_client_factory=webhook_service_module.GitHubClient,
        review_service=ReviewService(OllamaClient()),
    )


@pytest.mark.anyio
async def test_ignored_webhook_returns_ignored_response(db_session):
    """Ignored webhook events should return without external processing."""
    verification = make_verification(ignored_reason="branch_not_configured")

    response = await make_webhook_service(db_session).process_webhook(verification)

    assert response.status == "ignored"
    assert response.reason == "branch_not_configured"
    assert response.delivery_id == "test-delivery-001"


@pytest.mark.anyio
async def test_missing_verified_commit_information_returns_server_error(db_session):
    """Missing repository, branch, or commit information should be rejected."""
    verification = make_verification(branch=None)

    with pytest.raises(WebhookProcessingError) as exc_info:
        await make_webhook_service(db_session).process_webhook(verification)

    assert exc_info.value.status_code == 500
    assert "missing required commit information" in exc_info.value.detail


@pytest.mark.anyio
async def test_successful_webhook_processing(db_session):
    """A valid push should fetch the commit and invoke the review service."""
    verification = make_verification()
    commit_response = make_commit_response()

    github_context, github_client = make_github_context(commit_response)

    review_result = {
        "reviewed_file_count": 0,
        "skipped_file_count": 0,
        "reviews": [],
        "skipped_files": [],
    }

    with (
        patch(
            "app.services.webhook_service.GitHubClient",
            return_value=github_context,
        ),
        patch(
            "app.services.review_service.ReviewService.review_commit_files",
            new_callable=AsyncMock,
            return_value=review_result,
        ) as review_mock,
    ):
        response = await make_webhook_service(db_session).process_webhook(verification)

    github_client.fetch_commit.assert_awaited_once_with(
        "owner/test-repo",
        "abc123",
    )

    review_mock.assert_awaited_once_with(commit_response["files"])

    assert response.status != "ignored"
    assert response.repository == "owner/test-repo"
    assert response.commit == "abc123"
    assert response.commit_message == "Add sample feature"
    assert response.changed_file_count == 1
    assert response.reviewed_file_count == 0
    assert response.skipped_file_count == 0


@pytest.mark.anyio
async def test_issue_publishing_failure_does_not_fail_saved_review(
    db_session, monkeypatch
):
    """A valid push should fetch the commit and invoke the review service."""

    # Track whether the review was successfully persisted.
    original_save = ReviewRepository.save_review_run
    save_calls = 0

    async def tracked_save(self, *args, **kwargs):
        nonlocal save_calls
        result = await original_save(self, *args, **kwargs)
        save_calls += 1
        return result

    monkeypatch.setattr(
        ReviewRepository,
        "save_review_run",
        tracked_save,
    )

    # Simulate GitHub Issue publishing failing after review persistence.
    monkeypatch.setattr(
        "app.services.webhook_service.GitHubIssueService.create_issues",
        AsyncMock(side_effect=RuntimeError("Simulated issue publishing failure")),
    )

    verification = make_verification()
    commit_response = make_commit_response()

    github_context, github_client = make_github_context(commit_response)

    review_result = {
        "reviewed_file_count": 0,
        "skipped_file_count": 0,
        "reviews": [],
        "skipped_files": [],
    }

    with (
        patch(
            "app.services.webhook_service.GitHubClient",
            return_value=github_context,
        ),
        patch(
            "app.services.review_service.ReviewService.review_commit_files",
            new_callable=AsyncMock,
            return_value=review_result,
        ) as review_mock,
    ):
        response = await make_webhook_service(db_session).process_webhook(verification)

    github_client.fetch_commit.assert_awaited_once_with(
        "owner/test-repo",
        "abc123",
    )

    review_mock.assert_awaited_once_with(commit_response["files"])

    assert response.status != "ignored"
    assert response.repository == "owner/test-repo"
    assert response.commit == "abc123"
    assert response.commit_message == "Add sample feature"
    assert response.changed_file_count == 1
    assert response.reviewed_file_count == 0
    assert response.skipped_file_count == 0

    assert save_calls == 1


async def test_review_failure_returns_bad_gateway(db_session):
    """Review failures should be translated into a service-level error."""
    verification = make_verification()
    github_context, _ = make_github_context(make_commit_response())

    with (
        patch(
            "app.services.webhook_service.GitHubClient",
            return_value=github_context,
        ),
        patch(
            "app.services.review_service.ReviewService.review_commit_files",
            new_callable=AsyncMock,
            side_effect=RuntimeError("Simulated review failure"),
        ),
    ):
        with pytest.raises(WebhookProcessingError) as exc_info:
            await make_webhook_service(db_session).process_webhook(verification)

    assert exc_info.value.status_code == 502
    assert "AI code review failed" in exc_info.value.detail


@pytest.fixture
def anyio_backend():
    """Use asyncio as the backend for AnyIO tests."""
    return "asyncio"


@pytest.fixture
async def db_session(anyio_backend):
    """Provide an isolated asynchronous in-memory database."""
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        poolclass=StaticPool,
    )

    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

        testing_session = async_sessionmaker(
            bind=engine,
            autoflush=False,
            expire_on_commit=False,
        )

        async with testing_session() as session:
            yield session

    finally:
        await engine.dispose()


@pytest.mark.anyio
async def test_duplicate_delivery_returns_saved_review_without_reprocessing(
    db_session, monkeypatch
):
    """Repeated deliveries should return stored results without external calls."""
    # This test covers duplicate webhook handling, not GitHub Issue publishing.
    monkeypatch.setattr(
        "app.services.webhook_service.GitHubIssueService.create_issues",
        AsyncMock(return_value=0),
    )

    verification = make_verification()
    commit_response = make_commit_response()

    github_context, github_client = make_github_context(commit_response)

    review_result = {
        "reviewed_file_count": 1,
        "skipped_file_count": 0,
        "reviews": [
            {
                "path": "app/example.py",
                "status": "modified",
                "review": "## Review\\n\\nOne issue identified.",
                "findings": [
                    {
                        "title": "Example issue",
                        "severity": "HIGH",
                        "confidence": "HIGH",
                        "category": "security",
                        "line_numbers": [10],
                        "evidence": "Example vulnerable code",
                        "problem": "The code contains a security issue.",
                        "impact": "The issue could affect application security.",
                        "recommendation": "Correct the vulnerable implementation.",
                    }
                ],
                "issues_count": 1,
                "warnings_count": 0,
                "suggestions_count": 0,
            }
        ],
        "skipped_files": [],
    }

    # Process the first delivery and persist its review.
    with (
        patch(
            "app.services.webhook_service.GitHubClient",
            return_value=github_context,
        ),
        patch(
            "app.services.review_service.ReviewService.review_commit_files",
            new_callable=AsyncMock,
            return_value=review_result,
        ) as first_review_mock,
    ):
        first_response = await make_webhook_service(db_session).process_webhook(
            verification
        )

    assert first_response.status == "accepted"
    github_client.fetch_commit.assert_awaited_once_with(
        "owner/test-repo",
        "abc123",
    )
    first_review_mock.assert_awaited_once_with(commit_response["files"])

    # Process the same delivery again. Neither external dependency should run.
    with (
        patch("app.services.webhook_service.GitHubClient") as github_mock,
        patch(
            "app.services.review_service.ReviewService.review_commit_files",
            new_callable=AsyncMock,
        ) as review_mock,
    ):
        duplicate_response = await make_webhook_service(db_session).process_webhook(
            verification
        )

    assert duplicate_response.status == "duplicate"
    assert duplicate_response.delivery_id == verification.delivery_id
    assert duplicate_response.repository == "owner/test-repo"
    assert duplicate_response.commit == "abc123"
    assert duplicate_response.reviewed_file_count == 1
    assert duplicate_response.reviews[0].path == "app/example.py"

    github_mock.assert_not_called()
    review_mock.assert_not_awaited()


@pytest.mark.anyio
async def test_duplicate_recovery_lookup_failure_returns_server_error(db_session):
    """A failed concurrent-duplicate lookup should return a controlled 500."""
    verification = make_verification()
    commit_response = make_commit_response()
    github_context, _ = make_github_context(commit_response)

    service = make_webhook_service(db_session)

    # Inject the mocked GitHub context directly to prevent real API requests.
    service.github_client_factory = lambda: github_context

    lookup_error = RuntimeError("Database lookup unavailable")

    service.review_repository.get_by_delivery_id = AsyncMock(
        side_effect=[None, lookup_error]
    )
    service.review_repository.save_review_run = AsyncMock(
        side_effect=DuplicateDeliveryError("Concurrent duplicate")
    )

    review_result = {
        "reviewed_file_count": 0,
        "skipped_file_count": 0,
        "reviews": [],
        "skipped_files": [],
    }

    with patch(
        "app.services.review_service.ReviewService.review_commit_files",
        new_callable=AsyncMock,
        return_value=review_result,
    ):
        with pytest.raises(WebhookProcessingError) as exc_info:
            await service.process_webhook(verification)

    assert exc_info.value.status_code == 500
    assert "Could not verify whether the concurrent delivery" in (exc_info.value.detail)
    assert exc_info.value.__cause__ is lookup_error


@pytest.mark.anyio
async def test_all_failed_files_are_persisted_with_failed_status(db_session):
    """An entirely failed review must still be saved with its failure details."""
    verification = make_verification()
    commit_response = make_commit_response()
    github_context, _ = make_github_context(commit_response)

    failure_details = [
        {
            "path": "app/services/example.py",
            "error_type": "ValidationError",
            "error": "All chunks failed validation.",
            "chunk_failures": [
                {
                    "chunk_index": 1,
                    "start_line": 1,
                    "end_line": 20,
                    "error_type": "ValidationError",
                    "error": "Line numbers must be positive integers.",
                }
            ],
        }
    ]

    review_result = {
        "reviewed_file_count": 0,
        "skipped_file_count": 0,
        "failed_file_count": 1,
        "reviews": [],
        "skipped_files": [],
        "failed_files": failure_details,
    }

    with (
        patch(
            "app.services.webhook_service.GitHubClient",
            return_value=github_context,
        ),
        patch(
            "app.services.review_service.ReviewService.review_commit_files",
            new_callable=AsyncMock,
            return_value=review_result,
        ),
        patch(
            "app.services.webhook_service.GitHubIssueService.create_issues",
            new_callable=AsyncMock,
        ) as issue_mock,
    ):
        response = await make_webhook_service(db_session).process_webhook(verification)

    saved_run = await ReviewRepository(db_session).get_by_delivery_id(
        verification.delivery_id
    )

    assert saved_run is not None
    assert saved_run.status == "failed"
    assert saved_run.failure_details == failure_details
    assert saved_run.file_reviews == []
    assert response.failed_file_count == 1
    assert response.failed_files == failure_details

    # An entirely failed review must not create GitHub Issues.
    issue_mock.assert_not_awaited()


@pytest.mark.anyio
async def test_partial_review_is_persisted_with_completed_errors_status(
    db_session,
):
    """Successful file reviews must survive alongside failed file details."""
    from app.models.github import ReviewFileResult

    verification = make_verification()
    commit_response = make_commit_response()
    github_context, _ = make_github_context(commit_response)

    changed_file = commit_response["files"][0]
    file_path = (
        changed_file.path if hasattr(changed_file, "path") else changed_file["path"]
    )

    successful_review = ReviewFileResult(
        path=file_path,
        status="modified",
        review="Reviewed successfully.",
        quality="GOOD",
        summary="No major issues identified.",
        strengths=["Clear implementation."],
        areas_to_improve=[],
        findings=[],
        additional_suggestions=[],
        issues_count=0,
        warnings_count=0,
        suggestions_count=0,
    )

    failure_details = [
        {
            "path": "app/services/failed_example.py",
            "error_type": "PartialChunkFailure",
            "error": "One chunk failed; remaining chunks were reviewed.",
            "chunk_failures": [
                {
                    "chunk_index": 2,
                    "start_line": 25,
                    "end_line": 40,
                    "error_type": "ValidationError",
                    "error": "Invalid line number.",
                }
            ],
        }
    ]

    review_result = {
        "reviewed_file_count": 1,
        "skipped_file_count": 0,
        "failed_file_count": 1,
        "reviews": [successful_review],
        "skipped_files": [],
        "failed_files": failure_details,
    }

    with (
        patch(
            "app.services.webhook_service.GitHubClient",
            return_value=github_context,
        ),
        patch(
            "app.services.review_service.ReviewService.review_commit_files",
            new_callable=AsyncMock,
            return_value=review_result,
        ),
        patch(
            "app.services.webhook_service.GitHubIssueService.create_issues",
            new_callable=AsyncMock,
            return_value=0,
        ),
    ):
        response = await make_webhook_service(db_session).process_webhook(verification)

    saved_run = await ReviewRepository(db_session).get_by_delivery_id(
        verification.delivery_id
    )

    assert saved_run is not None
    assert saved_run.status == "completed_with_errors"
    assert saved_run.failure_details == failure_details
    assert len(saved_run.file_reviews) == 1
    assert saved_run.file_reviews[0].file_name == file_path
    assert response.reviewed_file_count == 1
    assert response.failed_file_count == 1
    assert response.failed_files == failure_details
