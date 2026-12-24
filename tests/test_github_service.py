import asyncio

import httpx
import pytest

from app.services.github_service import GitHubAPIError, GitHubClient


def test_get_json_wraps_timeout_error(monkeypatch):
    async def run_test():
        async with GitHubClient() as github:
            request = httpx.Request("GET", "https://api.github.com/test")

            async def mock_get(path, params=None):
                raise httpx.ReadTimeout("Request timed out", request=request)

            monkeypatch.setattr(github.client, "get", mock_get)

            with pytest.raises(GitHubAPIError) as exc_info:
                await github._get_json("/test")

            assert isinstance(exc_info.value.__cause__, httpx.ReadTimeout)
            assert "GitHub API request failed" in str(exc_info.value)

    asyncio.run(run_test())


def test_get_json_wraps_connection_error(monkeypatch):
    async def run_test():
        async with GitHubClient() as github:
            request = httpx.Request("GET", "https://api.github.com/test")

            async def mock_get(path, params=None):
                raise httpx.ConnectError("Connection failed", request=request)

            monkeypatch.setattr(github.client, "get", mock_get)

            with pytest.raises(GitHubAPIError) as exc_info:
                await github._get_json("/test")

            assert isinstance(exc_info.value.__cause__, httpx.ConnectError)

    asyncio.run(run_test())


def test_get_json_wraps_http_status_error(monkeypatch):
    async def run_test():
        async with GitHubClient() as github:
            request = httpx.Request("GET", "https://api.github.com/test")
            response = httpx.Response(500, request=request)

            async def mock_get(path, params=None):
                return response

            monkeypatch.setattr(github.client, "get", mock_get)

            with pytest.raises(GitHubAPIError) as exc_info:
                await github._get_json("/test")

            cause = exc_info.value.__cause__
            assert isinstance(cause, httpx.HTTPStatusError)
            assert cause.response.status_code == 500

    asyncio.run(run_test())


def test_get_json_wraps_invalid_json(monkeypatch):
    async def run_test():
        async with GitHubClient() as github:
            request = httpx.Request("GET", "https://api.github.com/test")
            response = httpx.Response(
                200,
                content=b"not-valid-json",
                request=request,
            )

            async def mock_get(path, params=None):
                return response

            monkeypatch.setattr(github.client, "get", mock_get)

            with pytest.raises(GitHubAPIError) as exc_info:
                await github._get_json("/test")

            assert isinstance(exc_info.value.__cause__, ValueError)
            assert str(exc_info.value) == "GitHub returned invalid JSON."

    asyncio.run(run_test())


def test_get_json_rejects_unexpected_json_structure(monkeypatch):
    async def run_test():
        async with GitHubClient() as github:
            request = httpx.Request("GET", "https://api.github.com/test")
            response = httpx.Response(
                200,
                json=["unexpected", "list"],
                request=request,
            )

            async def mock_get(path, params=None):
                return response

            monkeypatch.setattr(github.client, "get", mock_get)

            with pytest.raises(GitHubAPIError) as exc_info:
                await github._get_json("/test")

            assert str(exc_info.value) == (
                "GitHub returned an unexpected JSON response."
            )

    asyncio.run(run_test())
