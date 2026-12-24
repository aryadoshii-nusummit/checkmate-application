"""Common API response models."""

from typing import Any

from pydantic import BaseModel


class ApiResponse(BaseModel):
    success: bool
    message: str
    data: dict[str, Any] | list[Any] | None = None


# Self-review batch 2: configuration and data models.
