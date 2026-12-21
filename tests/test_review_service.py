from unittest.mock import AsyncMock

import pytest

from app.models.review import ReviewResult
from app.services.review_service import (
    ReviewService,
    _count_findings,
    _merge_review_results,
)


def make_review(
    summary="Review completed.",
    quality="GOOD",
    findings=None,
    strengths=None,
    areas_to_improve=None,
    suggestions=None,
):
    """Create a validated review result for service tests."""
    return ReviewResult.model_validate(
        {
            "summary": summary,
            "overall_quality": quality,
            "strengths": strengths or [],
            "areas_to_improve": areas_to_improve or [],
            "findings": findings or [],
            "additional_suggestions": suggestions or [],
        }
    )


def make_finding(
    title="Potential issue",
    severity="HIGH",
    line_numbers=None,
):
    """Create a valid finding for aggregation tests."""
    return {
        "title": title,
        "severity": severity,
        "confidence": "HIGH",
        "category": "correctness",
        "line_numbers": line_numbers or [3],
        "evidence": "The code contains a potentially unsafe operation.",
        "problem": "The operation may produce an unexpected result.",
        "impact": "This could cause incorrect application behaviour.",
        "recommendation": "Validate the input before processing it.",
    }


@pytest.mark.anyio
async def test_small_file_is_reviewed_in_one_chunk(monkeypatch):
    """A small file should result in exactly one Ollama request."""
    import app.services.review_service as review_module

    monkeypatch.setattr(review_module, "LINE_LIMIT", 120)

    client = AsyncMock()
    client.review_code.return_value = make_review()

    service = ReviewService(ollama_client=client)

    result = await service._review_file_chunks(
        path="example.py",
        content="def calculate():\n    return 10\n",
    )

    assert client.review_code.await_count == 1
    client.review_code.assert_awaited_once_with(
        file_path="example.py",
        code="def calculate():\n    return 10",
        start_line=1,
        context="",
    )

    assert result.summary == "Review completed."
    assert result.overall_quality == "GOOD"


@pytest.mark.anyio
async def test_large_file_is_reviewed_in_multiple_chunks(monkeypatch):
    """A large Python function should be reviewed in bounded chunks."""
    import app.services.review_service as review_module

    monkeypatch.setattr(review_module, "LINE_LIMIT", 4)

    source = "\n".join(
        [
            "def calculate():",
            "    first = 1",
            "    second = 2",
            "    third = 3",
            "    fourth = 4",
            "    fifth = 5",
            "    sixth = 6",
            "    seventh = 7",
            "    return first + second",
        ]
    )

    client = AsyncMock()
    client.review_code.return_value = make_review()

    service = ReviewService(ollama_client=client)

    await service._review_file_chunks(
        path="example.py",
        content=source,
    )

    assert client.review_code.await_count > 1

    for awaited_call in client.review_code.await_args_list:
        assert len(awaited_call.kwargs["code"].splitlines()) <= 4


@pytest.mark.anyio
async def test_chunk_calls_preserve_original_line_numbers(monkeypatch):
    """Each chunk should be sent with its original source line number."""
    import app.services.review_service as review_module

    monkeypatch.setattr(review_module, "LINE_LIMIT", 4)

    source = "\n".join(
        [
            "def calculate():",
            "    first = 1",
            "    second = 2",
            "    third = 3",
            "    fourth = 4",
            "    fifth = 5",
            "    sixth = 6",
            "    seventh = 7",
            "    return first + second",
        ]
    )

    client = AsyncMock()
    client.review_code.return_value = make_review()

    service = ReviewService(ollama_client=client)

    await service._review_file_chunks(
        path="example.py",
        content=source,
    )

    starts = [item.kwargs["start_line"] for item in client.review_code.await_args_list]

    assert starts[0] == 1
    assert len(starts) > 1
    assert all(start >= 1 for start in starts)
    assert starts == sorted(starts)


@pytest.mark.anyio
async def test_module_imports_are_provided_as_chunk_context(monkeypatch):
    """Later chunks should receive module imports as context."""
    import app.services.review_service as review_module

    monkeypatch.setattr(review_module, "LINE_LIMIT", 4)

    source = "\n".join(
        [
            "import os",
            "from pathlib import Path",
            "",
            "def calculate():",
            "    first = os.getcwd()",
            "    second = Path('.').exists()",
            "    third = 3",
            "    fourth = 4",
            "    fifth = 5",
            "    return first",
        ]
    )

    client = AsyncMock()
    client.review_code.return_value = make_review()

    service = ReviewService(ollama_client=client)

    await service._review_file_chunks(
        path="example.py",
        content=source,
    )

    assert client.review_code.await_count > 1

    for awaited_call in client.review_code.await_args_list:
        context = awaited_call.kwargs["context"]

        assert "import os" in context
        assert "from pathlib import Path" in context


def test_chunk_results_are_consolidated():
    """Findings and descriptive fields should be combined."""
    first = make_review(
        summary="First chunk reviewed.",
        quality="GOOD",
        strengths=["Input validation is present."],
        findings=[make_finding(line_numbers=[3])],
        suggestions=["Add more tests."],
    )

    second = make_review(
        summary="Second chunk reviewed.",
        quality="ACCEPTABLE",
        areas_to_improve=["Improve error handling."],
        findings=[
            make_finding(
                title="Another issue",
                severity="MEDIUM",
                line_numbers=[15],
            )
        ],
        suggestions=["Document edge cases."],
    )

    result = _merge_review_results(
        chunks=[
            # The merge uses the number of chunks for its summary.
            # These objects also represent the source chunk boundaries.
            __import__(
                "app.services.code_chunker",
                fromlist=["CodeChunk"],
            ).CodeChunk(1, 3, "first"),
            __import__(
                "app.services.code_chunker",
                fromlist=["CodeChunk"],
            ).CodeChunk(4, 6, "second"),
        ],
        results=[first, second],
    )

    assert "Reviewed 2 source chunks." in result.summary
    assert "First chunk reviewed." in result.summary
    assert "Second chunk reviewed." in result.summary
    assert result.overall_quality == "ACCEPTABLE"
    assert len(result.findings) == 2
    assert result.strengths == ["Input validation is present."]
    assert result.areas_to_improve == ["Improve error handling."]
    assert result.additional_suggestions == [
        "Add more tests.",
        "Document edge cases.",
    ]


def test_duplicate_findings_are_removed_during_consolidation():
    """Identical findings from different chunks should not be repeated."""
    finding = make_finding(
        title="Duplicate issue",
        severity="HIGH",
        line_numbers=[10],
    )

    first = make_review(findings=[finding])
    second = make_review(findings=[finding])

    from app.services.code_chunker import CodeChunk

    result = _merge_review_results(
        chunks=[
            CodeChunk(1, 10, "first"),
            CodeChunk(11, 20, "second"),
        ],
        results=[first, second],
    )

    assert len(result.findings) == 1


def test_worst_chunk_quality_is_used():
    """The file-level quality should reflect the weakest chunk."""
    from app.services.code_chunker import CodeChunk

    results = [
        make_review(quality="GOOD"),
        make_review(quality="NEEDS IMPROVEMENT"),
        make_review(quality="ACCEPTABLE"),
    ]

    chunks = [
        CodeChunk(1, 10, "first"),
        CodeChunk(11, 20, "second"),
        CodeChunk(21, 30, "third"),
    ]

    result = _merge_review_results(chunks, results)

    assert result.overall_quality == "NEEDS IMPROVEMENT"


def test_finding_counts_remain_consistent():
    """Issues, warnings, and suggestions should be counted correctly."""
    result = make_review(
        findings=[
            make_finding(severity="CRITICAL", line_numbers=[1]),
            make_finding(severity="HIGH", line_numbers=[2]),
            make_finding(severity="MEDIUM", line_numbers=[3]),
            make_finding(severity="LOW", line_numbers=[4]),
            make_finding(severity="INFO", line_numbers=[5]),
        ],
        suggestions=[
            "Add integration tests.",
            "Improve documentation.",
        ],
    )

    counts = _count_findings(result)

    assert counts == {
        "issues_count": 3,
        "warnings_count": 1,
        "suggestions_count": 3,
    }


@pytest.mark.anyio
async def test_unsupported_file_is_skipped():
    """Unsupported file extensions should not call Ollama."""
    client = AsyncMock()
    service = ReviewService(ollama_client=client)

    result = await service.review_commit_files(
        [
            {
                "path": "image.png",
                "content": "not source code",
                "status": "added",
            }
        ]
    )

    assert result["reviewed_file_count"] == 0
    assert result["skipped_file_count"] == 1
    assert result["skipped_files"][0]["reason"] == "unsupported_file_type"
    client.review_code.assert_not_awaited()


@pytest.mark.anyio
async def test_binary_file_is_skipped():
    """Binary content should not be sent to Ollama."""
    client = AsyncMock()
    service = ReviewService(ollama_client=client)

    result = await service.review_commit_files(
        [
            {
                "path": "example.py",
                "content": "print('hello')\x00binary",
                "status": "modified",
            }
        ]
    )

    assert result["reviewed_file_count"] == 0
    assert result["skipped_file_count"] == 1
    assert result["skipped_files"][0]["reason"] == "binary_file"
    client.review_code.assert_not_awaited()


@pytest.mark.anyio
async def test_failed_chunk_does_not_stop_later_chunks(monkeypatch):
    """A failed chunk must not prevent subsequent chunks from being reviewed."""
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    import app.services.review_service as review_module
    from app.models.review import ReviewResult
    from app.services.code_chunker import CodeChunk
    from app.services.review_service import ReviewService

    chunks = [
        CodeChunk(start_line=1, end_line=5, code="first chunk"),
        CodeChunk(start_line=6, end_line=10, code="second chunk"),
    ]
    monkeypatch.setattr(
        review_module,
        "chunk_code",
        lambda *args, **kwargs: chunks,
    )

    ollama = SimpleNamespace(
        review_code=AsyncMock(
            side_effect=[
                RuntimeError("Simulated first chunk failure"),
                ReviewResult(
                    summary="Second chunk reviewed successfully.",
                    overall_quality="GOOD",
                ),
            ]
        )
    )

    service = ReviewService(ollama_client=ollama)
    failures = []

    result = await service._review_file_chunks(
        path="example.py",
        content="first chunk\nsecond chunk",
        failures=failures,
    )

    assert ollama.review_code.await_count == 2
    assert len(failures) == 1
    assert failures[0]["path"] == "example.py"
    assert result.summary


@pytest.mark.anyio
async def test_failed_file_does_not_stop_later_files(monkeypatch):
    """A failed file must not prevent the next file from being reviewed."""
    from unittest.mock import AsyncMock

    import app.services.review_service as review_module
    from app.models.github import GitHubChangedFile
    from app.models.review import ReviewResult
    from app.services.review_service import ReviewService

    monkeypatch.setattr(
        review_module,
        "build_repository_context",
        lambda *args, **kwargs: "",
    )

    service = ReviewService(ollama_client=None)
    service._review_file_chunks = AsyncMock(
        side_effect=[
            RuntimeError("Simulated file review failure"),
            ReviewResult(
                summary="Second file reviewed successfully.",
                overall_quality="GOOD",
            ),
        ]
    )

    files = [
        GitHubChangedFile(
            path="first.py",
            status="modified",
            additions=1,
            deletions=0,
            changes=1,
            content="first = True",
        ),
        GitHubChangedFile(
            path="second.py",
            status="modified",
            additions=1,
            deletions=0,
            changes=1,
            content="second = True",
        ),
    ]

    result = await service.review_commit_files(files)

    assert service._review_file_chunks.await_count == 2
    assert result["reviewed_file_count"] == 1
    assert result["failed_file_count"] == 1
    assert len(result["reviews"]) == 1
    assert result["reviews"][0]["path"] == "second.py"
    assert result["failed_files"][0]["path"] == "first.py"
