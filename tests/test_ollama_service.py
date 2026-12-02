import asyncio
import json

import httpx
import pytest

from app.models.review import ReviewResult
from app.services.ollama_service import OllamaClient


def test_build_user_prompt_preserves_line_numbers_and_context():
    prompt = OllamaClient._build_user_prompt(
        file_path="payment.py",
        code="def process_payment():\n    return True",
        start_line=10,
        context="This function handles payment processing.",
    )

    assert "payment.py" in prompt
    assert "0010 | def process_payment():" in prompt
    assert "0011 |     return True" in prompt
    assert "This function handles payment processing." in prompt


def test_review_code_rejects_invalid_inputs():
    client = OllamaClient()

    with pytest.raises(ValueError):
        asyncio.run(client.review_code("", "valid code"))

    with pytest.raises(ValueError):
        asyncio.run(client.review_code("test.py", ""))

    with pytest.raises(ValueError):
        asyncio.run(client.review_code("test.py", "valid code", start_line=0))

    with pytest.raises(ValueError):
        asyncio.run(client.review_code("test.py", "valid code", context=123))


def test_review_code_successfully_parses_response(monkeypatch):
    client = OllamaClient()

    review_data = {
        "summary": "Code is well structured.",
        "overall_quality": "GOOD",
        "strengths": ["Clear function structure."],
        "areas_to_improve": [],
        "findings": [],
        "additional_suggestions": ["Add unit tests."],
    }

    request = httpx.Request(
        "POST",
        f"{client.base_url}/api/chat",
    )

    response = httpx.Response(
        200,
        json={
            "message": {
                "content": json.dumps(review_data),
            }
        },
        request=request,
    )

    captured = {}

    async def mock_post(self, url, **kwargs):
        captured["url"] = url
        captured["payload"] = kwargs["json"]
        return response

    monkeypatch.setattr(httpx.AsyncClient, "post", mock_post)

    result = asyncio.run(
        client.review_code(
            "payment.py",
            "def process_payment():\n    return True",
            start_line=10,
        )
    )

    assert isinstance(result, ReviewResult)
    assert result.summary == "Code is well structured."
    assert result.overall_quality == "GOOD"
    assert result.strengths == ["Clear function structure."]
    assert result.additional_suggestions == ["Add unit tests."]

    assert captured["url"].endswith("/api/chat")
    assert captured["payload"]["model"] == client.model
    assert captured["payload"]["stream"] is False
    assert captured["payload"]["format"] == "json"


def test_review_code_handles_timeout(monkeypatch):
    client = OllamaClient()

    request = httpx.Request(
        "POST",
        f"{client.base_url}/api/chat",
    )

    async def mock_post(self, url, **kwargs):
        raise httpx.ReadTimeout("Ollama request timed out", request=request)

    monkeypatch.setattr(httpx.AsyncClient, "post", mock_post)

    with pytest.raises(httpx.TimeoutException):
        asyncio.run(client.review_code("payment.py", "def process_payment(): pass"))


def test_review_code_handles_http_error(monkeypatch):
    client = OllamaClient()

    request = httpx.Request(
        "POST",
        f"{client.base_url}/api/chat",
    )

    response = httpx.Response(
        500,
        request=request,
    )

    async def mock_post(self, url, **kwargs):
        return response

    monkeypatch.setattr(httpx.AsyncClient, "post", mock_post)

    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(client.review_code("payment.py", "def process_payment(): pass"))
