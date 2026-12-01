import pytest

from app.services.code_chunker import chunk_code


def test_empty_source_returns_no_chunks():
    assert chunk_code("example.py", "", max_lines=10) == []


def test_rejects_invalid_line_limit():
    with pytest.raises(ValueError):
        chunk_code("example.py", "print('hello')", max_lines=0)


def test_small_python_file_stays_in_one_chunk():
    source = (
        "import os\n"
        "\n"
        "def greet():\n"
        "    return 'hello'\n"
    )

    chunks = chunk_code("example.py", source, max_lines=10)

    assert len(chunks) == 1
    assert chunks[0].start_line == 1
    assert chunks[0].end_line == 4
    assert "def greet" in chunks[0].code


def test_large_python_function_splits_at_statement_boundaries():
    source = (
        "def calculate():\n"
        + "".join(f"    value_{i} = {i}\n" for i in range(10))
    )

    chunks = chunk_code("example.py", source, max_lines=3)

    assert len(chunks) > 1
    assert all(chunk.line_count <= 3 for chunk in chunks)

    # The function header is retained as source in the first chunk.
    assert "def calculate():" in chunks[0].code

    # Later chunks retain the enclosing function as context.
    assert all(
        "def calculate():" in chunk.context
        for chunk in chunks[1:]
    )


def test_original_line_numbers_are_preserved():
    source = (
        "# file header\n"
        "\n"
        "def first():\n"
        "    return 1\n"
        "\n"
        "def second():\n"
        "    return 2\n"
    )

    chunks = chunk_code("example.py", source, max_lines=3)

    assert chunks[0].start_line == 1
    assert all(chunk.start_line >= 1 for chunk in chunks)
    assert all(chunk.end_line >= chunk.start_line for chunk in chunks)


def test_nested_class_and_method_context_is_preserved():
    source = (
        "class PaymentService:\n"
        "    def process(self):\n"
        + "".join(f"        step_{i} = {i}\n" for i in range(8))
    )

    chunks = chunk_code("payment.py", source, max_lines=3)

    assert len(chunks) > 1
    assert all(chunk.line_count <= 3 for chunk in chunks)

    later_contexts = [chunk.context for chunk in chunks[1:]]

    assert any("class PaymentService:" in item for item in later_contexts)
    assert any("def process(self):" in item for item in later_contexts)


def test_non_python_file_uses_line_based_chunks():
    source = "\n".join(f"line {number}" for number in range(1, 8))

    chunks = chunk_code("example.js", source, max_lines=3)

    assert len(chunks) == 3
    assert [chunk.start_line for chunk in chunks] == [1, 4, 7]
    assert [chunk.end_line for chunk in chunks] == [3, 6, 7]


def test_invalid_python_uses_safe_line_based_fallback():
    source = (
        "def broken(:\n"
        "    first = 1\n"
        "    second = 2\n"
        "    third = 3\n"
    )

    chunks = chunk_code("broken.py", source, max_lines=2)

    assert len(chunks) == 2
    assert all(chunk.line_count <= 2 for chunk in chunks)
    assert chunks[0].start_line == 1
    assert chunks[-1].end_line == 4


def test_oversized_non_compound_statement_uses_line_fallback():
    source = "value = (\n" + "".join(
        f"    {number},\n" for number in range(8)
    ) + ")"

    chunks = chunk_code("example.py", source, max_lines=3)

    assert len(chunks) > 1
    assert all(chunk.line_count <= 3 for chunk in chunks)


def test_all_original_lines_are_preserved_exactly_once():
    source = (
        "import os\n"
        "\n"
        "# First function\n"
        "def first():\n"
        "    return 1\n"
        "\n"
        "# Second function\n"
        "def second():\n"
        "    return 2\n"
        "\n"
        "# Third function\n"
        "def third():\n"
        "    return 3\n"
    )

    chunks = chunk_code("example.py", source, max_lines=3)

    reconstructed = "\n".join(chunk.code for chunk in chunks)

    assert reconstructed == "\n".join(source.splitlines())

    original_line_count = len(source.splitlines())
    chunk_line_count = sum(chunk.line_count for chunk in chunks)

    assert chunk_line_count == original_line_count
    assert all(chunk.line_count <= 3 for chunk in chunks)
