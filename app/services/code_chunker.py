"""Structure-aware source-code chunking for Checkmate."""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class CodeChunk:
    """A source-code section with its original file line range."""

    start_line: int
    end_line: int
    code: str
    context: str = ""

    @property
    def line_count(self) -> int:
        return self.end_line - self.start_line + 1


def chunk_code(
    file_path: str,
    code: str,
    max_lines: int,
) -> list[CodeChunk]:
    """
    Split source code into manageable chunks without losing source lines.

    Python files use AST statement boundaries where possible. Other
    languages and invalid Python use line-based splitting.

    Module imports and enclosing definitions are provided separately
    as context, without duplicating them in the reviewed source.
    """
    if max_lines < 1:
        raise ValueError("max_lines must be at least 1.")

    if not code:
        return []

    lines = code.splitlines()

    if not lines:
        return []

    if Path(file_path).suffix.lower() != ".py":
        return _chunk_by_lines(lines, max_lines)

    try:
        tree = ast.parse(code)
    except SyntaxError:
        return _chunk_by_lines(lines, max_lines)

    chunks = _chunk_python_nodes(
        nodes=tree.body,
        lines=lines,
        max_lines=max_lines,
        parent_context="",
        range_start=1,
        range_end=len(lines),
    )

    module_imports = [
        ast.get_source_segment(code, node)
        for node in tree.body
        if isinstance(node, (ast.Import, ast.ImportFrom))
    ]

    import_context = ""

    if module_imports:
        import_context = (
            "Module imports (context only; not part of the reviewed source):\n"
            + "\n".join(
                item for item in module_imports if item
            )
        )

    return [
        CodeChunk(
            start_line=chunk.start_line,
            end_line=chunk.end_line,
            code=chunk.code,
            context="\n\n".join(
                part
                for part in (import_context, chunk.context)
                if part
            ),
        )
        for chunk in chunks
    ]


def _node_start(node: ast.AST) -> int:
    """Return the first source line, including decorators."""
    start = getattr(node, "lineno", 1)

    decorators = getattr(node, "decorator_list", None)

    if decorators:
        start = min(start, *(item.lineno for item in decorators))

    return start


def _node_end(node: ast.AST) -> int:
    """Return the last source line occupied by an AST node."""
    return getattr(
        node,
        "end_lineno",
        getattr(node, "lineno", 1),
    )


def _make_chunk(
    lines: list[str],
    start_line: int,
    end_line: int,
    context: str = "",
) -> CodeChunk:
    """Create a chunk using one-based original file line numbers."""
    return CodeChunk(
        start_line=start_line,
        end_line=end_line,
        code="\n".join(lines[start_line - 1 : end_line]),
        context=context,
    )


def _chunk_python_nodes(
    nodes: list[ast.stmt],
    lines: list[str],
    max_lines: int,
    parent_context: str,
    range_start: int,
    range_end: int,
) -> list[CodeChunk]:
    """
    Pack adjacent AST statements while preserving every source line.

    Comments and blank lines between statements are included rather
    than discarded.
    """
    if not nodes:
        return _chunk_by_lines(
            lines[range_start - 1 : range_end],
            max_lines,
            start_line=range_start,
            context=parent_context,
        )

    chunks: list[CodeChunk] = []
    group_start: int | None = None
    group_end: int | None = None
    cursor = range_start

    def flush_group() -> None:
        nonlocal group_start, group_end

        if group_start is None or group_end is None:
            return

        chunks.append(
            _make_chunk(
                lines=lines,
                start_line=group_start,
                end_line=group_end,
                context=parent_context,
            )
        )

        group_start = None
        group_end = None

    for node in nodes:
        node_end = _node_end(node)

        segment_start = cursor
        segment_end = node_end
        segment_size = segment_end - segment_start + 1

        if segment_size > max_lines:
            flush_group()

            chunks.extend(
                _split_oversized_node(
                    node=node,
                    lines=lines,
                    max_lines=max_lines,
                    parent_context=parent_context,
                    segment_start=segment_start,
                    segment_end=segment_end,
                )
            )

            cursor = node_end + 1
            continue

        if group_start is None:
            group_start = segment_start

        proposed_size = node_end - group_start + 1

        if proposed_size > max_lines:
            flush_group()
            group_start = segment_start

        group_end = node_end
        cursor = node_end + 1

    # Preserve trailing comments and blank lines.
    if cursor <= range_end:
        if group_start is None:
            trailing_start = cursor
        else:
            proposed_size = range_end - group_start + 1

            if proposed_size <= max_lines:
                group_end = range_end
                flush_group()
                return chunks

            flush_group()
            trailing_start = cursor

        chunks.extend(
            _chunk_by_lines(
                lines[trailing_start - 1 : range_end],
                max_lines,
                start_line=trailing_start,
                context=parent_context,
            )
        )

        return chunks

    flush_group()
    return chunks


def _split_oversized_node(
    node: ast.stmt,
    lines: list[str],
    max_lines: int,
    parent_context: str,
    segment_start: int,
    segment_end: int,
) -> list[CodeChunk]:
    """
    Split oversized classes and functions at body statement boundaries.

    The original definition header appears in source only once.
    Subsequent body chunks receive that header as separate context.
    """
    compound_types = (
        ast.ClassDef,
        ast.FunctionDef,
        ast.AsyncFunctionDef,
    )

    if not isinstance(node, compound_types) or not node.body:
        return _chunk_by_lines(
            lines[segment_start - 1 : segment_end],
            max_lines,
            start_line=segment_start,
            context=parent_context,
        )

    first_body_start = _node_start(node.body[0])
    header_end = first_body_start - 1

    definition_start = _node_start(node)

    header = "\n".join(
        lines[definition_start - 1 : header_end]
    ).strip()

    if parent_context and header:
        child_context = f"{parent_context}\n\n{header}"
    else:
        child_context = parent_context or header

    chunks: list[CodeChunk] = []

    # Keep leading comments and the definition header in source.
    if segment_start <= header_end:
        chunks.extend(
            _chunk_by_lines(
                lines[segment_start - 1 : header_end],
                max_lines,
                start_line=segment_start,
                context=parent_context,
            )
        )

    # Recursively split the body while retaining definition context.
    chunks.extend(
        _chunk_python_nodes(
            nodes=node.body,
            lines=lines,
            max_lines=max_lines,
            parent_context=child_context,
            range_start=header_end + 1,
            range_end=segment_end,
        )
    )

    return chunks


def _chunk_by_lines(
    lines: list[str],
    max_lines: int,
    start_line: int = 1,
    context: str = "",
) -> list[CodeChunk]:
    """Fallback splitter for non-Python or unparsable source code."""
    chunks: list[CodeChunk] = []

    for offset in range(0, len(lines), max_lines):
        section = lines[offset : offset + max_lines]

        section_start = start_line + offset
        section_end = section_start + len(section) - 1

        chunks.append(
            CodeChunk(
                start_line=section_start,
                end_line=section_end,
                code="\n".join(section),
                context=context,
            )
        )

    return chunks
