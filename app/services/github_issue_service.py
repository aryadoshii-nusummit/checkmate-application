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
    # Classify concrete defects separately from optional improvements.
    # Broad words such as "error" and "exception" are not sufficient
    # evidence of a bug because they also appear in recommendations.
    def _category(finding: dict) -> str:
        category = str(finding.get("category", "")).strip().lower()

        # Explicit security and defect categories are strong indicators.
        bug_categories = {
            "bug",
            "security",
            "vulnerability",
            "correctness",
            "data integrity",
        }

        if category in bug_categories:
            return "Bug"

        # Look for specific, concrete defect indicators rather than
        # generic terms that can describe ordinary code improvements.
        text = " ".join(
            str(finding.get(key, ""))
            for key in ("title", "problem", "impact")
        ).lower()

        bug_indicators = (
            "vulnerability",
            "sql injection",
            "command injection",
            "code injection",
            "cross-site scripting",
            "authentication bypass",
            "authorization bypass",
            "unauthorized access",
            "data loss",
            "data corruption",
            "race condition",
            "null pointer dereference",
            "incorrect result",
            "incorrect calculation",
            "crashes the application",
            "exposes sensitive information",
            "leaks sensitive information",
        )

        return (
            "Bug"
            if any(indicator in text for indicator in bug_indicators)
            else "Enhancement"
        )

    @staticmethod
    # Identify a finding by its repository, file, and code location.
    # This keeps the marker stable when the AI changes its wording.
    def _marker(repository: str, path: str, finding: dict) -> str:
        line_numbers = finding.get("line_numbers") or []

        # Normalize line numbers so their order and duplicates do not matter.
        normalized_lines = sorted(
            {
                int(line)
                for line in line_numbers
                if isinstance(line, int)
                or (isinstance(line, str) and line.isdigit())
            }
        )

        location = ",".join(map(str, normalized_lines))

        # Fall back to evidence, then title, when line numbers are unavailable.
        if not location:
            location = " ".join(
                str(finding.get("evidence", "")).strip().lower().split()
            )

        if not location:
            location = " ".join(
                str(finding.get("title", "")).strip().lower().split()
            )

        identity = "|".join(
            (
                repository.strip().lower(),
                path.replace("\\", "/").strip("/").lower(),
                location,
            )
        )

        digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()
        return f"checkmate-finding-{digest}"

    @staticmethod
    # Identify the same finding even when its line numbers change.
    # The repository and file keep identical findings in different projects
    # or files separate.
    def _semantic_marker(repository: str, path: str, finding: dict) -> str:
        description = finding.get("problem") or finding.get("title") or ""
        normalized_description = " ".join(
            str(description).strip().lower().split()
        )
        identity = "|".join(
            (
                repository.strip().lower(),
                path.replace("\\", "/").strip("/").lower(),
                normalized_description,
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
            client = github

            if not GITHUB_TOKEN:
                logger.warning(
                    "GitHub Issues skipped: GITHUB_TOKEN is not configured."
                )
                return 0

            for review in reviews:
                path = str(review.get("path", "unknown"))

                # Keep ordinary findings and optional recommendations separate
                # so recommendations are always published as Enhancements.
                review_items = [
                    (finding, False)
                    for finding in (review.get("findings") or [])
                ]

                suggestions = review.get("additional_suggestions") or []
                if isinstance(suggestions, (str, dict)):
                    suggestions = [suggestions]

                for suggestion in suggestions:
                    if isinstance(suggestion, str):
                        suggestion_text = suggestion.strip()
                        if not suggestion_text:
                            continue
                        suggestion = {
                            "title": suggestion_text,
                            "problem": suggestion_text,
                        }
                    elif isinstance(suggestion, dict):
                        suggestion = dict(suggestion)
                    else:
                        continue

                    # Normalize the AI's suggestion into the existing issue format.
                    suggestion["category"] = "enhancement"
                    suggestion.setdefault(
                        "title",
                        suggestion.get("suggestion")
                        or suggestion.get("description")
                        or "Code improvement suggestion",
                    )
                    suggestion.setdefault(
                        "problem",
                        suggestion.get("description")
                        or suggestion.get("suggestion")
                        or suggestion["title"],
                    )
                    review_items.append((suggestion, True))

                for finding, is_suggestion in review_items:
                    if not isinstance(finding, dict):
                        continue

                    # Search by stable finding description first.
                    marker = self._semantic_marker(repository, path, finding)

                    # Retain the previous location marker for older issues.
                    legacy_marker = self._marker(repository, path, finding)

                    try:
                        search_data = await client.search_issues(
                            repository,
                            marker,
                        )

                        # Older issues contain the original location marker.
                        # Check it as a fallback before creating a new issue.
                        if (
                            search_data.get("total_count", 0) == 0
                            and legacy_marker != marker
                        ):
                            search_data = await client.search_issues(
                                repository,
                                legacy_marker,
                            )

                        if search_data.get("total_count", 0) > 0:
                            logger.info(
                                "Skipping existing finding issue: %s", marker
                            )
                            continue

                        category = (
                            "Enhancement"
                            if is_suggestion
                            else self._category(finding)
                        )
                        title = re.sub(
                            r"\s+",
                            " ",
                            str(finding.get("title", "Code review finding")),
                        ).strip()[:220]

                        await client.create_issue(
                            repository=repository,
                            title=f"[{category}] {title}",
                            body=self._issue_body(
                                finding, path, commit_sha, marker
                            ),
                        )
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
