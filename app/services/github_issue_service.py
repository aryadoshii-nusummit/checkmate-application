"""Publish individual code review findings as GitHub Issues."""

import hashlib
import logging
import re
from collections.abc import Callable
from typing import Any

from app.config.settings import GITHUB_TOKEN

logger = logging.getLogger(__name__)


# Coordinates the creation of GitHub Issues for findings produced


# by Checkmate's code-review pipeline.


# It reuses the existing GitHub client rather than creating a


# separate HTTP client for issue-related operations.


class GitHubIssueService:
    """Create and deduplicate GitHub Issues for review findings."""

    # Store the injected GitHub client factory so API communication

    # follows the same configuration and authentication as other services.

    def __init__(self, github_client_factory: Callable[[], Any]) -> None:
        self.github_client_factory = github_client_factory

    @staticmethod
    # Classify a finding as a Bug or an Enhancement.
    # Defects, security problems, and incorrect behaviour are Bugs;
    # improvement-oriented recommendations are Enhancements.
    def _category(finding: dict) -> str:
        text = " ".join(
            str(finding.get(key, ""))
            for key in ("category", "title", "problem", "impact")
        ).lower()

        bug_terms = (
            "bug",
            "vulnerab",
            "security",
            "error",
            "incorrect",
            "crash",
            "failure",
            "injection",
            "authentication",
            "authorization",
            "exploit",
            "exception",
            "data loss",
            "race condition",
            "null pointer",
        )

        return "Bug" if any(term in text for term in bug_terms) else "Enhancement"

    @staticmethod
    # Generate a stable identifier for this finding.
    # The marker is based on finding details and repository context,
    # allowing later reviews to recognise an issue already created
    # for the same finding.
    def _marker(repository: str, path: str, finding: dict) -> str:
        identity = "|".join(
            (
                repository.lower(),
                path.lower(),
                str(finding.get("category", "")).strip().lower(),
                str(finding.get("title", "")).strip().lower(),
                str(finding.get("evidence", "")).strip().lower(),
            )
        )
        digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()
        return f"checkmate-finding-{digest}"

    @staticmethod
    # Build a readable GitHub Issue description containing the
    # finding details, affected code location, severity, impact,
    # recommended fix, commit reference, and duplicate-detection marker.
    def _issue_body(
        finding: dict,
        path: str,
        commit_sha: str,
        marker: str,
    ) -> str:
        lines = finding.get("line_numbers") or []
        line_text = ", ".join(str(line) for line in lines) or "Not specified"

        return f"""## Code review finding

**File:** `{path}`
**Lines:** {line_text}
**Severity:** {finding.get("severity", "Not specified")}
**Confidence:** {finding.get("confidence", "Not specified")}

### Description
{finding.get("problem", "No problem description provided.")}

### Evidence
```text
{finding.get("evidence", "No evidence provided.")}
```

### Impact
{finding.get("impact", "No impact description provided.")}

### Suggested fix
{finding.get("recommendation", "No recommendation provided.")}

**Commit:** `{commit_sha}`

<!-- {marker} -->
"""

    # Publish one GitHub Issue for each review finding.

    # Before creating an issue, search for its marker to avoid

    # creating another issue for a finding that was already reported.

    # API failures are handled without making an already-saved review fail.

    async def create_issues(
        self,
        repository: str,
        commit_sha: str,
        reviews: list[dict],
    ) -> int:
        """Create one issue per finding, skipping known findings."""
        parts = repository.split("/")
        if len(parts) != 2 or not all(parts):
            logger.error("Invalid repository for GitHub Issues: %s", repository)
            return 0

        created = 0

        async with self.github_client_factory() as github:
            client = github.client

            if not GITHUB_TOKEN:
                logger.warning("GitHub Issues skipped: GITHUB_TOKEN is not configured.")
                return 0

            for review in reviews:
                path = str(review.get("path", "unknown"))

                for finding in review.get("findings") or []:
                    if not isinstance(finding, dict):
                        continue

                    marker = self._marker(repository, path, finding)

                    try:
                        search_response = await client.get(
                            "/search/issues",
                            params={
                                "q": f"repo:{repository} is:issue {marker}",
                                "per_page": 1,
                            },
                        )
                        search_response.raise_for_status()
                        search_data = search_response.json()

                        if search_data.get("total_count", 0) > 0:
                            logger.info("Skipping existing finding issue: %s", marker)
                            continue

                        category = self._category(finding)
                        title = re.sub(
                            r"\s+",
                            " ",
                            str(finding.get("title", "Code review finding")),
                        ).strip()[:220]

                        response = await client.post(
                            f"/repos/{repository}/issues",
                            json={
                                "title": f"[{category}] {title}",
                                "body": self._issue_body(
                                    finding, path, commit_sha, marker
                                ),
                            },
                        )
                        response.raise_for_status()
                        created += 1

                        logger.info(
                            "Created %s issue for finding in %s",
                            category,
                            path,
                        )

                    except Exception:
                        logger.exception(
                            "GitHub issue creation failed for %s in %s",
                            finding.get("title", "unknown finding"),
                            repository,
                        )

        return created
