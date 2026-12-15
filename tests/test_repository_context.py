"""Tests for bounded cross-file repository context."""

from app.models.github import GitHubChangedFile
from app.services.repository_context import build_repository_context


def make_file(
    path: str,
    content: str | None,
    status: str = "modified",
) -> GitHubChangedFile:
    """Create a GitHub changed-file test object."""
    return {
        "path": path,
        "status": status,
        "additions": 1,
        "deletions": 0,
        "changes": 1,
        "patch": None,
        "content": content,
    }


def test_python_import_includes_related_changed_file():
    """A Python module import should include the matching changed file."""
    source = make_file(
        "app/api/users.py",
        "from app.services.user_service import UserService\nservice = UserService()\n",
    )
    related = make_file(
        "app/services/user_service.py",
        "class UserService:\n"
        "    def get_user(self, user_id):\n"
        "        return user_id\n",
    )

    context = build_repository_context(
        file_path=source["path"],
        content=source["content"] or "",
        files=[source, related],
    )

    assert "app/services/user_service.py" in context
    assert "class UserService" in context
    assert "context only" in context


def test_relative_javascript_import_includes_related_file():
    """A relative JavaScript import should resolve to its changed file."""
    source = make_file(
        "src/controllers/users.js",
        'import { getUser } from "../services/userService.js";\n',
    )
    related = make_file(
        "src/services/userService.js",
        "export function getUser(id) {\n    return id;\n}\n",
    )

    context = build_repository_context(
        file_path=source["path"],
        content=source["content"] or "",
        files=[source, related],
    )

    assert "src/services/userService.js" in context
    assert "getUser" in context


def test_unrelated_changed_file_is_not_included():
    """Unrelated changed files should not be added as context."""
    source = make_file(
        "app/api/users.py",
        "from app.services.user_service import UserService\n",
    )
    unrelated = make_file(
        "app/services/payment_service.py",
        "class PaymentService:\n    pass\n",
    )

    context = build_repository_context(
        file_path=source["path"],
        content=source["content"] or "",
        files=[source, unrelated],
    )

    assert context == ""


def test_missing_and_binary_content_are_ignored():
    """Files without usable source content must be ignored."""
    source = make_file(
        "app/api/users.py",
        "from app.services.user_service import UserService\n",
    )
    missing = make_file(
        "app/services/user_service.py",
        None,
    )
    binary = make_file(
        "app/services/user_service_binary.py",
        "class UserService:\n\x00binary",
    )

    context = build_repository_context(
        file_path=source["path"],
        content=source["content"] or "",
        files=[source, missing, binary],
    )

    assert context == ""


def test_context_is_bounded_to_three_related_files():
    """Only a maximum of three related changed files should be included."""
    source = make_file(
        "app/main.py",
        "\n".join(
            [
                "from app.services.alpha import Alpha",
                "from app.services.beta import Beta",
                "from app.services.gamma import Gamma",
                "from app.services.delta import Delta",
            ]
        ),
    )

    related_files = [
        make_file(
            f"app/services/{name}.py",
            f"class {name.title()}:\n    pass\n",
        )
        for name in ("alpha", "beta", "gamma", "delta")
    ]

    context = build_repository_context(
        file_path=source["path"],
        content=source["content"] or "",
        files=[source, *related_files],
    )

    included_files = [
        name
        for name in ("alpha.py", "beta.py", "gamma.py", "delta.py")
        if name in context
    ]

    assert len(included_files) == 3
    assert len(context) <= 3200


def test_file_without_imports_returns_empty_context():
    """Files without detectable references need no repository context."""
    source = make_file(
        "app/utils/calculator.py",
        "def add(first, second):\n    return first + second\n",
    )
    related = make_file(
        "app/utils/formatter.py",
        "def format_value(value):\n    return str(value)\n",
    )

    context = build_repository_context(
        file_path=source["path"],
        content=source["content"] or "",
        files=[source, related],
    )

    assert context == ""
