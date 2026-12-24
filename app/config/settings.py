"""Central application configuration loaded from environment variables and .env."""

import os

from dotenv import load_dotenv

# Load environment variables from the project's .env file.
# This allows developers to configure the application locally without
# hardcoding credentials, service URLs, or environment-specific values.
load_dotenv()

# ---------------------------------------------------------------------------
# General application configuration
# ---------------------------------------------------------------------------

# Define the application name displayed in FastAPI documentation.
APP_NAME = os.getenv(
    "CHECKMATE_APP_NAME",
    "Checkmate Code Review System",
)

# ---------------------------------------------------------------------------
# GitHub integration configuration
# ---------------------------------------------------------------------------

# Shared secret used to verify the authenticity of incoming GitHub webhooks.
GITHUB_WEBHOOK_SECRET = os.getenv(
    "GITHUB_WEBHOOK_SECRET",
    "",
).strip()

# Base URL of the GitHub REST API.
GITHUB_API_URL = os.getenv(
    "GITHUB_API_URL",
    "https://api.github.com",
).rstrip("/")

# Personal access token used to authenticate requests to the GitHub API.
GITHUB_TOKEN = os.getenv(
    "GITHUB_TOKEN",
    "",
).strip()

# ---------------------------------------------------------------------------
# Ollama configuration
# ---------------------------------------------------------------------------

# Base URL of the local Ollama server that generates AI code reviews.
OLLAMA_BASE_URL = os.getenv(
    "OLLAMA_BASE_URL",
    "http://localhost:11434",
).rstrip("/")

# Name of the language model used to analyze source code.
OLLAMA_MODEL = os.getenv(
    "OLLAMA_MODEL",
    "qwen2.5-coder:3b",
).strip()

# Maximum number of seconds to wait for Ollama to complete a review.
OLLAMA_TIMEOUT_SECONDS = float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "120"))

# ---------------------------------------------------------------------------
# Code review configuration
# ---------------------------------------------------------------------------

# Define which repository branches are eligible for automated reviews.
ALLOWED_BRANCHES = {
    branch.strip()
    for branch in os.getenv(
        "CHECKMATE_ALLOWED_BRANCHES",
        "main,develop",
    ).split(",")
    if branch.strip()
}

# Determine which portion of a file should be reviewed.
# "changed" focuses on modified code, while "full_file" requests
# analysis of the complete file.
REVIEW_SCOPE = (
    os.getenv(
        "CHECKMATE_REVIEW_SCOPE",
        "changed",
    )
    .strip()
    .lower()
)

# Select the level of detail expected in the generated review.
# "high_level" provides a broader overview, while "detail" requests
# more specific findings and explanations.
REVIEW_TYPE = (
    os.getenv(
        "CHECKMATE_REVIEW_TYPE",
        "detail",
    )
    .strip()
    .lower()
)

# Maximum number of source lines included in each AI review chunk.
# Smaller chunks reduce the risk of Ollama generating incomplete responses.
LINE_LIMIT = int(os.getenv("CHECKMATE_LINE_LIMIT", "60"))

# ---------------------------------------------------------------------------
# Configuration validation
# ---------------------------------------------------------------------------

# Ensure the configured review scope is one of the supported options.
if REVIEW_SCOPE not in {"changed", "full_file"}:
    raise ValueError("CHECKMATE_REVIEW_SCOPE must be 'changed' or 'full_file'.")

# Ensure the configured review type is supported by the application.
if REVIEW_TYPE not in {"high_level", "detail"}:
    raise ValueError("CHECKMATE_REVIEW_TYPE must be 'high_level' or 'detail'.")

# A line limit below one would make the chunking configuration unusable.
if LINE_LIMIT < 1:
    raise ValueError("CHECKMATE_LINE_LIMIT must be greater than zero.")

# A zero or negative timeout would prevent Ollama requests from
# having a meaningful amount of time to complete.
if OLLAMA_TIMEOUT_SECONDS <= 0:
    raise ValueError("OLLAMA_TIMEOUT_SECONDS must be greater than zero.")
