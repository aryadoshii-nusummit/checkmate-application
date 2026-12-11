"""Build bounded context from related files in the same GitHub commit."""

import posixpath
import re
from pathlib import PurePosixPath

from app.models.github import GitHubChangedFile

_MAX_RELATED_FILES = 3
_MAX_CONTEXT_CHARS = 3200
_MAX_FILE_CONTEXT_CHARS = 1000

_SUPPORTED_SUFFIXES = {
    ".py",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".mjs",
    ".cjs",
    ".java",
    ".kt",
    ".go",
    ".rs",
    ".cs",
    ".cpp",
    ".cc",
    ".c",
    ".h",
    ".hpp",
    ".rb",
    ".php",
    ".swift",
}

_PATTERNS = (
    # JavaScript, TypeScript, Java, C/C++, and similar quoted imports.
    re.compile(r"""(?:from|import)\s*["']([^"']+)["']"""),
    re.compile(r"""require\s*\(\s*["']([^"']+)["']\s*\)"""),
    re.compile(r"""#\s*include\s*[<"]([^>"]+)[>"]"""),
    # Python imports.
    re.compile(
        r"^\s*(?:from)\s+([A-Za-z_][\w.]*)\s+import\b",
        re.MULTILINE,
    ),
    re.compile(
        r"^\s*import\s+([A-Za-z_][\w.]*)",
        re.MULTILINE,
    ),
    # Go imports.
    re.compile(r'^\s*"([^"]+)"\s*$', re.MULTILINE),
)


def _normalise_path(path: str) -> str:
    """Normalize path separators and remove leading relative markers."""
    return path.replace("\\", "/").lstrip("./")


def _module_path(reference: str) -> str:
    """Convert a module reference into a comparable path."""
    reference = reference.strip().replace("\\", "/")

    if reference.startswith("."):
        return reference

    # Dotted module names are common in Python and Java.
    if "/" not in reference and "." in reference:
        return reference.replace(".", "/")

    return reference


def _extract_references(content: str) -> set[str]:
    """Extract likely module and file references from source text."""
    references: set[str] = set()

    for pattern in _PATTERNS:
        for match in pattern.finditer(content):
            reference = match.group(1).strip()

            if reference:
                references.add(reference)

    return references


def _candidate_matches(
    source_path: str,
    reference: str,
    candidate_path: str,
) -> bool:
    """Check whether a reference plausibly points to a changed file."""
    source = _normalise_path(source_path)
    candidate = _normalise_path(candidate_path)
    reference = _module_path(reference)

    if not reference:
        return False

    if reference.startswith("."):
        resolved = posixpath.normpath(
            posixpath.join(posixpath.dirname(source), reference)
        )
    else:
        resolved = reference.lstrip("/")

    candidate_without_suffix = str(PurePosixPath(candidate).with_suffix(""))
    resolved_without_suffix = str(PurePosixPath(resolved).with_suffix(""))

    # Exact path or package-directory match.
    if (
        candidate_without_suffix == resolved_without_suffix
        or candidate_without_suffix.startswith(resolved_without_suffix + "/")
    ):
        return True

    # A module may be imported without its repository-root prefix.
    if candidate_without_suffix.endswith(
        "/" + resolved_without_suffix
    ) or candidate_without_suffix.endswith("/" + resolved_without_suffix + "/__init__"):
        return True

    # Match a direct module filename, but avoid empty or tiny references.
    module_name = PurePosixPath(resolved_without_suffix).name

    return (
        len(module_name) > 1
        and PurePosixPath(candidate).stem.casefold() == module_name.casefold()
    )


def _make_excerpt(content: str) -> str:
    """Create a small excerpt from a related changed file."""
    lines = content.splitlines()
    excerpt = "\n".join(lines[:20]).strip()

    if len(excerpt) > _MAX_FILE_CONTEXT_CHARS:
        excerpt = excerpt[:_MAX_FILE_CONTEXT_CHARS].rstrip() + "\n[Excerpt truncated]"
    elif len(lines) > 20:
        excerpt += "\n[Remaining file content omitted]"

    return excerpt


def build_repository_context(
    file_path: str,
    content: str,
    files: list[GitHubChangedFile],
) -> str:
    """
    Build bounded context from related changed files.

    Context is limited to directly referenced files in the same commit.
    It is supplementary evidence and is not itself reviewed as source code.
    """
    references = _extract_references(content)

    if not references:
        return ""

    candidates: list[tuple[int, str, str, str]] = []

    for changed_file in files:
        candidate_path = changed_file["path"]
        candidate_content = changed_file["content"]

        if candidate_path == file_path:
            continue

        if not isinstance(candidate_content, str):
            continue

        if not candidate_content.strip() or "\x00" in candidate_content:
            continue

        suffix = PurePosixPath(candidate_path).suffix.lower()

        if suffix not in _SUPPORTED_SUFFIXES:
            continue

        match_count = sum(
            _candidate_matches(
                source_path=file_path,
                reference=reference,
                candidate_path=candidate_path,
            )
            for reference in references
        )

        if match_count:
            candidates.append(
                (
                    match_count,
                    candidate_path,
                    changed_file["status"],
                    candidate_content,
                )
            )

    # Prefer files matched by more references; use path for stable ordering.
    candidates.sort(key=lambda item: (-item[0], item[1]))

    sections: list[str] = []
    total_chars = 0

    for _, path, status, candidate_content in candidates[:_MAX_RELATED_FILES]:
        excerpt = _make_excerpt(candidate_content)

        section = (
            f"Related changed file: {path}\n"
            f"Change status: {status}\n"
            f"Reference excerpt:\n{excerpt}"
        )

        remaining = _MAX_CONTEXT_CHARS - total_chars

        if remaining <= 0:
            break

        if len(section) > remaining:
            section = section[:remaining].rstrip() + "\n[Repository context truncated]"

        sections.append(section)
        total_chars += len(section)

    if not sections:
        return ""

    return (
        "Related repository files (context only). "
        "Use these excerpts to understand dependencies and contracts. "
        "Do not assume omitted code is absent, and do not report a defect "
        "solely because a related excerpt is incomplete.\n\n" + "\n\n".join(sections)
    )
