import asyncio

import pytest

import app.services.github_issue_service as issue_module
from app.services.github_issue_service import GitHubIssueService


class FakeResponse:
    def __init__(self, data=None):
        self.data = data or {}

    def raise_for_status(self):
        return None

    def json(self):
        return self.data


class FakeGitHubAPI:
    def __init__(self, existing_count=0, get_error=None, post_error=None):
        self.existing_count = existing_count
        self.get_error = get_error
        self.post_error = post_error
        self.get_calls = []
        self.post_calls = []

    async def get(self, url, **kwargs):
        self.get_calls.append((url, kwargs))
        if self.get_error:
            raise self.get_error
        return FakeResponse({"total_count": self.existing_count, "items": []})

    async def post(self, url, **kwargs):
        self.post_calls.append((url, kwargs))
        if self.post_error:
            raise self.post_error
        return FakeResponse({"number": len(self.post_calls)})


class FakeGitHubContext:
    def __init__(self, api):
        self.client = api

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


def make_service(api):
    return GitHubIssueService(github_client_factory=lambda: FakeGitHubContext(api))


def sample_reviews():
    return [
        {
            "file_path": "app/services/payment.py",
            "file": "app/services/payment.py",
            "path": "app/services/payment.py",
            "findings": [
                {
                    "title": "SQL injection vulnerability",
                    "severity": "HIGH",
                    "confidence": "HIGH",
                    "category": "security",
                    "line_numbers": [20, 21],
                    "evidence": "Unsafe SQL query construction",
                    "problem": "User input is included directly in a SQL query.",
                    "impact": "An attacker could access or modify database records.",
                    "recommendation": "Use parameterized SQL queries.",
                },
                {
                    "title": "Improve variable naming",
                    "severity": "LOW",
                    "confidence": "MEDIUM",
                    "category": "maintainability",
                    "line_numbers": [35],
                    "evidence": "The variable name is unclear.",
                    "problem": "The variable name makes the code harder to understand.",
                    "impact": "This reduces maintainability.",
                    "recommendation": "Use a descriptive variable name.",
                },
            ],
        }
    ]


@pytest.fixture(autouse=True)
def github_token(monkeypatch):
    monkeypatch.setattr(issue_module, "GITHUB_TOKEN", "test-token")


def test_creates_one_issue_per_finding_and_classifies_them():
    api = FakeGitHubAPI()
    service = make_service(api)

    created = asyncio.run(
        service.create_issues(
            repository="owner/repository",
            commit_sha="abc123",
            reviews=sample_reviews(),
        )
    )

    assert created == 2
    assert len(api.post_calls) == 2
    assert "[Bug]" in api.post_calls[0][1]["json"]["title"]
    assert "[Enhancement]" in api.post_calls[1][1]["json"]["title"]


def test_issue_body_contains_finding_context():
    api = FakeGitHubAPI()
    service = make_service(api)

    asyncio.run(
        service.create_issues(
            repository="owner/repository",
            commit_sha="abc123",
            reviews=sample_reviews(),
        )
    )

    body = api.post_calls[0][1]["json"]["body"]

    assert "app/services/payment.py" in body
    assert "20" in body
    assert "HIGH" in body
    assert "SQL injection" in api.post_calls[0][1]["json"]["title"]
    assert "parameterized SQL" in body
    assert "abc123" in body


def test_skips_findings_that_already_have_an_issue():
    api = FakeGitHubAPI(existing_count=1)
    service = make_service(api)

    created = asyncio.run(
        service.create_issues(
            repository="owner/repository",
            commit_sha="abc123",
            reviews=sample_reviews(),
        )
    )

    assert created == 0
    assert len(api.post_calls) == 0


def test_search_api_failure_does_not_raise():
    api = FakeGitHubAPI(get_error=RuntimeError("GitHub search unavailable"))
    service = make_service(api)

    created = asyncio.run(
        service.create_issues(
            repository="owner/repository",
            commit_sha="abc123",
            reviews=sample_reviews(),
        )
    )

    assert created == 0
    assert len(api.post_calls) == 0


def test_issue_creation_api_failure_does_not_raise():
    api = FakeGitHubAPI(post_error=RuntimeError("GitHub issue creation failed"))
    service = make_service(api)

    created = asyncio.run(
        service.create_issues(
            repository="owner/repository",
            commit_sha="abc123",
            reviews=sample_reviews(),
        )
    )

    assert created == 0


def test_skips_issue_creation_without_github_token(monkeypatch):
    monkeypatch.setattr(issue_module, "GITHUB_TOKEN", "")
    api = FakeGitHubAPI()
    service = make_service(api)

    created = asyncio.run(
        service.create_issues(
            repository="owner/repository",
            commit_sha="abc123",
            reviews=sample_reviews(),
        )
    )

    assert created == 0
    assert len(api.get_calls) == 0
    assert len(api.post_calls) == 0
