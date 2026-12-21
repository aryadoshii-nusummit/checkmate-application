"""Coordinate structured AI code reviews for changed GitHub files."""

import logging
import os

from app.config.settings import LINE_LIMIT
from app.constants.review import REVIEWABLE_EXTENSIONS
from app.models.github import (
    GitHubChangedFile,
    ReviewFileResult,
    ReviewServiceResult,
    SkippedFileResult,
)
from app.models.review import ReviewResult
from app.services.code_chunker import CodeChunk, chunk_code
from app.services.ollama_service import OllamaClient
from app.services.repository_context import build_repository_context

logger = logging.getLogger(__name__)


_QUALITY_ORDER = {
    "GOOD": 0,
    "ACCEPTABLE": 1,
    "NEEDS IMPROVEMENT": 2,
}


def _enum_value(value: object) -> str:
    """Return a plain string for either an enum or string value."""
    return str(getattr(value, "value", value))


def _unique_strings(items: list[str]) -> list[str]:
    """Keep unique non-empty strings while preserving their original order."""
    unique: list[str] = []
    seen: set[str] = set()

    for item in items:
        if not isinstance(item, str) or not item.strip():
            continue

        key = item.strip().casefold()

        if key not in seen:
            seen.add(key)
            unique.append(item.strip())

    return unique


def _merge_review_results(
    chunks: list[CodeChunk],
    results: list[ReviewResult],
) -> ReviewResult:
    """
    Consolidate chunk-level AI results into one file-level result.

    Finding line numbers remain unchanged because every chunk is reviewed
    using its original source-file line range.
    """
    if not results:
        raise ValueError("At least one chunk review result is required.")

    summaries = _unique_strings([result.summary for result in results])

    strengths = _unique_strings(
        [item for result in results for item in result.strengths]
    )

    areas_to_improve = _unique_strings(
        [item for result in results for item in result.areas_to_improve]
    )

    additional_suggestions = _unique_strings(
        [item for result in results for item in result.additional_suggestions]
    )

    findings = []
    seen_findings: set[tuple] = set()

    for result in results:
        for finding in result.findings:
            key = (
                _enum_value(finding.severity),
                str(finding.category).casefold(),
                finding.title.strip().casefold(),
                tuple(sorted(finding.line_numbers)),
            )

            if key not in seen_findings:
                seen_findings.add(key)
                findings.append(finding)

    # The file-level quality reflects the weakest chunk assessment.
    overall_quality = max(
        (result.overall_quality for result in results),
        key=lambda quality: _QUALITY_ORDER.get(
            _enum_value(quality),
            0,
        ),
    )

    summary = " ".join(summaries)

    if len(chunks) > 1:
        summary = f"Reviewed {len(chunks)} source chunks. {summary}"

    return ReviewResult.model_validate(
        {
            "summary": summary,
            "overall_quality": overall_quality,
            "strengths": strengths,
            "areas_to_improve": areas_to_improve,
            "findings": findings,
            "additional_suggestions": additional_suggestions,
        }
    )


def _format_review_report(result: ReviewResult) -> str:
    """Convert a validated review result into a readable Markdown report."""
    sections = [
        "## Review Summary",
        result.summary,
        f"**Overall quality:** {_enum_value(result.overall_quality)}",
    ]

    if result.strengths:
        sections.extend(["\n## Strengths"])
        sections.extend(f"- {item}" for item in result.strengths)

    if result.areas_to_improve:
        sections.extend(["\n## Areas to Improve"])
        sections.extend(f"- {item}" for item in result.areas_to_improve)

    sections.append("\n## Findings")

    if not result.findings:
        sections.append("No significant issues identified in the supplied code.")
    else:
        for finding in result.findings:
            lines = ", ".join(str(number) for number in finding.line_numbers)

            sections.extend(
                [
                    f"\n### {finding.title}",
                    (
                        f"**Severity:** {_enum_value(finding.severity)} | "
                        f"**Confidence:** {_enum_value(finding.confidence)} | "
                        f"**Category:** {finding.category}"
                    ),
                    f"**Lines:** {lines}",
                    f"**Evidence:** {finding.evidence}",
                    f"**Problem:** {finding.problem}",
                    f"**Impact:** {finding.impact}",
                    f"**Recommendation:** {finding.recommendation}",
                ]
            )

    if result.additional_suggestions:
        sections.append("\n## Additional Suggestions")
        sections.extend(
            f"- {suggestion}" for suggestion in result.additional_suggestions
        )

    return "\n\n".join(sections)


def _count_findings(result: ReviewResult) -> dict[str, int]:
    """Calculate consistent issue, warning, and suggestion totals."""
    issues = sum(
        _enum_value(finding.severity) in {"CRITICAL", "HIGH", "MEDIUM"}
        for finding in result.findings
    )

    warnings = sum(
        _enum_value(finding.severity) == "LOW" for finding in result.findings
    )

    suggestions = sum(
        _enum_value(finding.severity) == "INFO" for finding in result.findings
    ) + len(result.additional_suggestions)

    return {
        "issues_count": issues,
        "warnings_count": warnings,
        "suggestions_count": suggestions,
    }


class ReviewService:
    """Coordinate code reviews using an injected Ollama client."""

    def __init__(self, ollama_client: OllamaClient) -> None:
        """Initialize the review service with its AI client."""
        self.ollama_client = ollama_client

    async def _review_file_chunks(
        self,
        path: str,
        content: str,
        repository_context: str = "",
        failures: list[dict[str, object]] | None = None,
    ) -> ReviewResult:
        """Review all chunks of a file and combine their results."""
        chunks = chunk_code(
            file_path=path,
            code=content,
            max_lines=LINE_LIMIT,
        )

        if not chunks:
            raise ValueError(f"No reviewable source chunks were produced for {path}.")

        chunk_results: list[ReviewResult] = []
        successful_chunks: list[CodeChunk] = []

        for index, chunk in enumerate(chunks, start=1):
            logger.info(
                "Reviewing source chunk %d/%d for %s (lines %d-%d)",
                index,
                len(chunks),
                path,
                chunk.start_line,
                chunk.end_line,
            )

            combined_context = "\n\n".join(
                part for part in (chunk.context, repository_context) if part
            )

            try:
                result = await self.ollama_client.review_code(
                    file_path=path,
                    code=chunk.code,
                    start_line=chunk.start_line,
                    context=combined_context,
                )
            except Exception as exc:
                logger.exception(
                    "AI review failed for %s, chunk (lines %d-%d)",
                    path,
                    chunk.start_line,
                    chunk.end_line,
                )

                if failures is None:
                    raise

                failures.append(
                    {
                        "path": path,
                        "chunk_index": index,
                        "start_line": chunk.start_line,
                        "end_line": chunk.end_line,
                        "error_type": type(exc).__name__,
                        "error": str(exc)[:500],
                    }
                )
                continue

            chunk_results.append(result)
            successful_chunks.append(chunk)

        merged_result = _merge_review_results(successful_chunks, chunk_results)

        if failures:
            merged_result.summary = (
                f"PARTIAL REVIEW: {len(successful_chunks)} of {len(chunks)} "
                f"chunks reviewed successfully; {len(failures)} chunk(s) failed. "
                f"{merged_result.summary}"
            )

        return merged_result

    async def review_commit_files(
        self,
        files: list[GitHubChangedFile],
    ) -> ReviewServiceResult:
        """
        Review eligible files from a GitHub commit.

        Large files are split into bounded source chunks. Their results
        are consolidated into one review per file. Related changed files
        provide bounded repository context. Files that cannot be reviewed
        are reported explicitly.
        """
        reviews: list[ReviewFileResult] = []
        skipped_files: list[SkippedFileResult] = []
        failed_files: list[dict[str, object]] = []

        for file in files:
            path = file["path"]
            content = file["content"]
            extension = os.path.splitext(path)[1].lower()

            if extension not in REVIEWABLE_EXTENSIONS:
                skipped_files.append(
                    {
                        "path": path,
                        "reason": "unsupported_file_type",
                    }
                )
                continue

            if not isinstance(content, str) or not content.strip():
                skipped_files.append(
                    {
                        "path": path,
                        "reason": "content_unavailable",
                    }
                )
                continue

            if "\x00" in content:
                skipped_files.append(
                    {
                        "path": path,
                        "reason": "binary_file",
                    }
                )
                continue

            repository_context = build_repository_context(
                file_path=path,
                content=content,
                files=files,
            )

            chunk_failures: list[dict[str, object]] = []

            try:
                result = await self._review_file_chunks(
                    path=path,
                    content=content,
                    repository_context=repository_context,
                    failures=chunk_failures,
                )
            except Exception as exc:
                logger.exception(
                    "AI review processing failed for file %s",
                    path,
                )
                failed_files.append(
                    {
                        "path": path,
                        "error_type": type(exc).__name__,
                        "error": str(exc)[:500],
                        "chunk_failures": chunk_failures,
                    }
                )
                continue

            if chunk_failures:
                failed_files.append(
                    {
                        "path": path,
                        "error_type": "PartialChunkFailure",
                        "error": (
                            f"{len(chunk_failures)} source chunk(s) failed; "
                            "the remaining chunks were reviewed."
                        ),
                        "chunk_failures": chunk_failures,
                    }
                )

            counts = _count_findings(result)

            reviews.append(
                {
                    "path": path,
                    "status": file["status"],
                    "review": _format_review_report(result),
                    "quality": _enum_value(result.overall_quality),
                    "summary": result.summary,
                    "strengths": result.strengths,
                    "areas_to_improve": result.areas_to_improve,
                    "findings": [
                        finding.model_dump(mode="json") for finding in result.findings
                    ],
                    "additional_suggestions": result.additional_suggestions,
                    **counts,
                }
            )

        logger.info(
            "Commit review processing finished: reviewed=%d skipped=%d failed=%d",
            len(reviews),
            len(skipped_files),
            len(failed_files),
        )

        return {
            "reviewed_file_count": len(reviews),
            "skipped_file_count": len(skipped_files),
            "failed_file_count": len(failed_files),
            "reviews": reviews,
            "skipped_files": skipped_files,
            "failed_files": failed_files,
        }
