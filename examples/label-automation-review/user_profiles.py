"""Benchmark for automatic GitHub Bug and Enhancement labels.

This file intentionally contains issues for Checkmate to review.
"""

USERS = {
    1: {"id": 1, "name": "Alice", "email": "alice@example.com"},
    2: {"id": 2, "name": "Bob", "email": "bob@example.com"},
}


def get_user_profile(requesting_user_id: int, profile_user_id: int):
    """Return a user's profile."""
    profile = USERS.get(profile_user_id)

    if profile is None:
        return None

    # Intentional bug: the requesting user's identity is never checked.
    return profile


def list_users():
    """Return all registered users."""
    # Enhancement opportunity: there is no pagination for large user lists.
    return list(USERS.values())
