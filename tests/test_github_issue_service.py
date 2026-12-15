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

    async def search_issues(self, repository, marker):
        """Simulate the shared client's issue-search method."""
        response = await self.get(
            "/search/issues",
            params={
                "q": f"repo:{repository} is:issue {marker}",
                "per_page": 1,
            },
        )
        response.raise_for_status()
        return response.json()

    async def create_issue(self, repository, title, body, labels=None):
        """Simulate the shared client's issue-creation method."""
        payload = {"title": title, "body": body}
        if labels:
            payload["labels"] = labels

        response = await self.post(
            f"/repos/{repository}/issues",
            json=payload,
        )
        response.raise_for_status()
        return response.json()


class FakeGitHubContext:
    def __init__(self, api):
        self.client = api

    async def __aenter__(self):
        return self.client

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


@pytest.mark.parametrize(
    ("finding", "expected"),
    [
        (
            {"category": "security", "title": "SQL injection vulnerability"},
            "Bug",
        ),
        (
            {
                "category": "reliability and resilience",
                "title": "Exception handling for resource management",
                "problem": "Try-except blocks could be improved.",
                "impact": "Maintainability could be better.",
            },
            "Enhancement",
        ),
        (
            {
                "category": "reliability and resilience",
                "title": "Exception handling for error messages",
                "problem": "Provide more specific error messages.",
            },
            "Enhancement",
        ),
        (
            {
                "category": "correctness",
                "title": "Incorrect order total calculation",
            },
            "Bug",
        ),
        (
            {
                "category": "maintainability",
                "title": "Improve variable naming",
            },
            "Enhancement",
        ),
    ],
)
def test_category_classifies_findings_correctly(finding, expected):
    assert GitHubIssueService._category(finding) == expected


def test_marker_is_stable_when_finding_wording_changes():
    """Wording changes should not create a new marker at the same location."""
    first = {
        "line_numbers": [20, 21],
        "title": "Unsafe payment validation",
        "evidence": "Missing validation before charge",
    }
    revised = {
        "line_numbers": [21, 20],
        "title": "Payment input needs stronger checks",
        "evidence": "Validation should happen before charging",
    }

    first_marker = GitHubIssueService._marker(
        "owner/repository", "app/services/payment.py", first
    )
    revised_marker = GitHubIssueService._marker(
        "owner/repository", "app/services/payment.py", revised
    )

    assert first_marker == revised_marker


def test_marker_changes_when_finding_line_numbers_change():
    """A finding moved to different lines receives a different marker."""
    first = {"line_numbers": [20, 21], "title": "Finding"}
    moved = {"line_numbers": [22, 23], "title": "Finding"}

    first_marker = GitHubIssueService._marker(
        "owner/repository", "app/services/payment.py", first
    )
    moved_marker = GitHubIssueService._marker(
        "owner/repository", "app/services/payment.py", moved
    )

    assert first_marker != moved_marker


def test_additional_suggestions_are_published_as_enhancements():
    api = FakeGitHubAPI()
    service = make_service(api)
    reviews = sample_reviews()
    reviews[0]["additional_suggestions"] = [
        "Use a dedicated payment processing provider."
    ]

    created = asyncio.run(
        service.create_issues(
            repository="owner/repository",
            commit_sha="abc123",
            reviews=reviews,
        )
    )

    assert created == 3
    title = api.post_calls[2][1]["json"]["title"]
    assert title.startswith("[Enhancement]")
    assert "dedicated payment processing provider" in title


def test_semantic_marker_is_stable_when_finding_moves_lines():
    first = {
        "line_numbers": [20, 21],
        "problem": "The payment amount is not validated.",
    }
    moved = {
        "line_numbers": [35, 36],
        "problem": "The payment amount is not validated.",
    }

    assert GitHubIssueService._semantic_marker(
        "owner/repository", "app/services/payment.py", first
    ) == GitHubIssueService._semantic_marker(
        "owner/repository", "app/services/payment.py", moved
    )


def test_semantic_marker_distinguishes_different_findings():
    first = {"problem": "The payment amount is not validated."}
    second = {"problem": "The user identity is not verified."}

    assert GitHubIssueService._semantic_marker(
        "owner/repository", "app/services/payment.py", first
    ) != GitHubIssueService._semantic_marker(
        "owner/repository", "app/services/payment.py", second
    )


def test_semantic_marker_distinguishes_different_files():
    finding = {"problem": "The payment amount is not validated."}

    assert GitHubIssueService._semantic_marker(
        "owner/repository", "app/services/payment.py", finding
    ) != GitHubIssueService._semantic_marker(
        "owner/repository", "app/services/order.py", finding
    )
