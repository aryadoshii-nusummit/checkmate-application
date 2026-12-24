"""Pydantic model for the health-check API response."""

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str
    service: str


# Self-review batch 2: configuration and data models.
