# ♟️ Checkmate
### Intelligent Code Reviews. Automated. Context-Aware. Locally Powered.

**Checkmate** is an AI-powered GitHub code review system that automatically analyzes code changes whenever a developer pushes commits to a configured repository.

Built with **FastAPI, Python, GitHub Webhooks, Ollama, and asynchronous SQLAlchemy**, Checkmate retrieves changed files, understands code structure and repository context, and generates structured AI-powered code reviews.

The project goes beyond simply sending code to an LLM. It incorporates a modular service architecture, AST-aware code chunking, cross-file context, reliable database persistence, duplicate webhook protection, Docker-based deployment, and automated testing.

> **The goal:** Build a reliable, extensible code-review pipeline that understands more than individual code snippets and integrates naturally into a developer's GitHub workflow.

---

## 1. What Checkmate Does

<details>
<summary><b>Core capabilities</b></summary>

| Capability | Description |
|---|---|
| GitHub Integration | Automatically receives push events through GitHub Webhooks |
| Webhook Security | HMAC-SHA256 signature verification and event/branch filtering |
| Commit Analysis | Retrieves commit details and changed-file content through the GitHub REST API |
| Intelligent Chunking | Uses AST-aware Python code segmentation to preserve logical code boundaries |
| Repository Awareness | Identifies related files and supplies bounded cross-file context |
| AI Code Review | Uses the local Qwen2.5-Coder model through Ollama |
| Structured Findings | Produces severity, confidence, evidence, impact, and recommendations |
| Review Persistence | Stores review runs and individual file results in SQLite |
| Duplicate Protection | Prevents repeated delivery processing and duplicate persistence |
| Async Architecture | Uses asynchronous database and external API operations |
| Containerization | Runs the API and AI infrastructure through Docker Compose |
| Automated Quality | Includes pytest, Ruff, Alembic checks, and GitHub Actions CI |

</details>

## 2. Technology Stack

| Technology | Role in Checkmate |
|---|---|
| Python 3.14 | Core application language |
| FastAPI | Webhook API and application endpoints |
| Pydantic | Typed models and structured data validation |
| SQLAlchemy 2.x | Asynchronous ORM and database operations |
| SQLite | Persistent review storage |
| Alembic | Version-controlled database migrations |
| HTTPX | Asynchronous HTTP communication |
| GitHub REST API | Commit and changed-file retrieval |
| Ollama | Local LLM inference |
| Qwen2.5-Coder 3B | AI code-review model |
| Python AST | Structural Python code analysis and chunking |
| Docker & Compose | Containerized application and AI services |
| pytest | Automated unit and integration testing |
| Ruff | Linting and formatting |
| GitHub Actions | Continuous integration |

---

## 3. System Architecture

Checkmate follows a layered, dependency-injected architecture. Each major responsibility is separated into its own component, making the application easier to test, maintain, and extend.

```mermaid
flowchart TD
    A["Developer Pushes Code"] --> B["GitHub Webhook"]
    B --> C["FastAPI Endpoint"]
    C --> D["Signature Verification"]
    D --> E["Event & Branch Filtering"]
    E --> F["WebhookService"]

    F --> G["Duplicate Delivery Check"]
    G --> H["GitHub Client"]
    H --> I["Commit & Changed Files"]

    I --> J["ReviewService"]
    J --> K["Code Chunker"]
    K --> L["Repository Context Builder"]
    L --> M["OllamaClient"]
    M --> N["Qwen2.5-Coder"]

    N --> O["Structured Review Results"]
    O --> P["ReviewRepository"]
    P --> Q[("SQLite Database")]

    F --> R["Webhook Response"]
```

### Architectural responsibilities

| Layer | Responsibility |
|---|---|
| API | Accepts requests and handles webhook endpoints |
| Dependencies | Creates and injects application services |
| Models | Defines typed request, response, and review structures |
| Services | Coordinates webhook processing and AI review orchestration |
| Repositories | Handles database queries and persistence |
| Database | Manages asynchronous sessions and database connectivity |
| Observability | Provides structured logging and delivery-level tracking |

### Dependency Injection and Service Separation

One of the major architectural improvements was moving away from tightly coupled service logic.

The application now uses explicit dependencies, including:

- `WebhookService` for webhook orchestration.
- `ReviewService` for AI review coordination.
- `ReviewRepository` for database persistence.
- `GitHubClientFactory` for GitHub client construction.
- `OllamaClient` for local model communication.

This separation makes it possible to mock external dependencies, test services independently, and avoid mixing API, business logic, AI processing, and database responsibilities.

---

## 4. Major Engineering Developments

The following improvements formed the core of the engineering work carried out on Checkmate.

### 4.1 Database Architecture: Synchronous to Asynchronous

<badge color="success">Major architectural improvement</badge>

The original database implementation relied on synchronous database operations. This was upgraded to an asynchronous SQLAlchemy architecture.

**What changed:**

- Migrated repository operations to `AsyncSession`.
- Introduced an asynchronous database engine and session factory.
- Converted database operations to awaited calls.
- Integrated `aiosqlite` for asynchronous SQLite access.
- Added proper session lifecycle and rollback handling.
- Removed automatic table creation from application startup.
- Introduced Alembic-managed schema migrations.

**Why it mattered:** Database operations no longer block the application through synchronous ORM calls, and persistence responsibilities are separated from application startup.

### 4.2 Alembic Database Migrations

A proper migration workflow was introduced instead of relying on `Base.metadata.create_all()` during application initialization.

| Improvement | Implementation |
|---|---|
| Migration management | Alembic |
| Initial schema | Baseline migration |
| Existing database preservation | Database backup before migration adoption |
| Existing schema alignment | `alembic stamp head` |
| Application startup | `alembic upgrade head` |
| Schema verification | `alembic check` |

The existing database was preserved during migration adoption, and the schema was aligned with the Alembic baseline rather than unnecessarily recreating tables.

This established a repeatable database upgrade process.

### 4.3 AST-Aware Code Chunking

<badge color="success">Core AI-processing improvement</badge>

One of the most important challenges was handling large source files without losing meaningful code structure.

Sending an entire large file to an LLM can create context limitations, reduce review quality, and make findings harder to associate with the original source.

Checkmate introduced an AST-aware code chunking engine.

**How it works:**

1. Parses supported Python source using Python's AST module.
2. Identifies logical boundaries such as functions, classes, methods, and imports.
3. Divides source code into manageable chunks.
4. Preserves original line numbers.
5. Carries structural context, including enclosing class information.
6. Splits oversized statements when necessary.
7. Uses a line-based fallback for non-Python files and Python syntax errors.

```mermaid
flowchart TD
    A["Source File"] --> B{"Python AST Parsing"}
    B -->|Successful| C["Identify Classes & Functions"]
    B -->|Unsupported or Invalid| D["Line-Based Fallback"]

    C --> E["Build Logical Chunks"]
    E --> F["Preserve Line Numbers & Context"]
    D --> G["Fallback Chunks"]

    F --> H["Review-Ready Code"]
    G --> H
```

**Result:** The AI reviewer receives more meaningful sections of code instead of arbitrary fragments, while findings can retain their relationship to the original source lines.

### 4.4 Repository-Aware and Multi-File Reviews

Reviewing files independently is not always sufficient. A changed API endpoint may depend on a service, model, repository, or utility elsewhere in the project.

To address this, Checkmate gained a repository-context retrieval component.

It:

- Examines imports and relationships in changed files.
- Identifies relevant related source files.
- Extracts bounded code excerpts.
- Supplies related-file context alongside the primary code chunk.
- Limits context size to avoid overwhelming the model.

**Context safeguards:**

| Limit | Configuration |
|---|---:|
| Maximum related files | 3 |
| Maximum total context | 3,200 characters |
| Maximum excerpt per file | 1,000 characters |
| Maximum excerpt lines | 20 |

The implementation supports multiple source extensions, including Python, JavaScript, TypeScript, Java, Go, Rust, C#, C/C++, Ruby, PHP, Kotlin, and Swift.

```mermaid
flowchart LR
    A["Changed API File"] --> B["Import Analysis"]
    B --> C["Related Service"]
    B --> D["Related Model"]
    B --> E["Related Utility"]

    C --> F["Bounded Context"]
    D --> F
    E --> F

    F --> G["AI Review with Cross-File Context"]
```

The feature was also verified through a real multi-file GitHub webhook test, involving two changed files, commit retrieval, AI processing, and database persistence.

### 4.5 Pydantic Models and Structured Review Results

The application was strengthened with typed Pydantic models instead of relying on loosely structured dictionaries throughout the review pipeline.

The review result includes:

| Field | Purpose |
|---|---|
| `summary` | Overall review summary |
| `overall_quality` | `GOOD`, `ACCEPTABLE`, or `NEEDS IMPROVEMENT` |
| `strengths` | Positive aspects of the implementation |
| `areas_to_improve` | Identified improvement areas |
| `findings` | Structured code-review findings |
| `additional_suggestions` | Further recommendations |

Each finding carries structured information:

- Title
- Severity
- Confidence
- Category
- Original line numbers
- Evidence
- Problem description
- Impact
- Recommendation

**Severity levels:** `CRITICAL`, `HIGH`, `MEDIUM`, `LOW`, `INFO`.

**Confidence levels:** `HIGH`, `MEDIUM`.

This makes review output easier to validate, persist, consume, and present consistently.

### 4.6 Ollama Integration and AI Review Optimization

Checkmate uses a locally hosted AI model rather than depending on a remote commercial inference API.

| Component | Configuration |
|---|---|
| Runtime | Ollama |
| Model | `qwen2.5-coder:3b` |
| Context window | 4,096 tokens |
| Maximum prediction tokens | 900 |
| Temperature | 0.1 |
| Response format | Structured JSON |
| Streaming | Disabled |

The AI review prompt was refined to cover:

- Security vulnerabilities
- Correctness and logical errors
- Performance concerns
- Reliability and exception handling
- Architecture and maintainability
- Data protection
- Testing gaps
- Configuration and operational risks
- Finding severity and confidence
- Evidence-based recommendations
- False-positive reduction

The inference configuration and prompt were also optimized to make local CPU-based inference more manageable.

---

## 5. GitHub Webhook Processing and Reliability

The webhook pipeline was strengthened beyond basic event reception.

### Webhook processing flow

```mermaid
flowchart TD
    A["Incoming GitHub Event"] --> B["Verify HMAC Signature"]
    B --> C{"Valid Event?"}
    C -->|No| D["Reject Request"]
    C -->|Yes| E["Validate Event & Branch"]
    E --> F["Check Delivery ID"]
    F --> G{"Already Processed?"}
    G -->|Yes| H["Return Duplicate Result"]
    G -->|No| I["Fetch Commit"]
    I --> J["Review Changed Files"]
    J --> K["Persist Review Transaction"]
    K --> L["Return Processing Result"]
```

### Reliability improvements

| Area | Improvement |
|---|---|
| Signature verification | HMAC-SHA256 validation |
| Event filtering | Push-event validation |
| Branch filtering | Configured allowed branches |
| Duplicate handling | Delivery ID lookup |
| Database safety | Unique delivery constraint |
| Concurrent deliveries | Integrity-error recovery |
| Failure handling | Controlled service-level errors |
| Logging | Delivery-aware structured logs |

### Duplicate delivery protection

GitHub may deliver the same webhook more than once, and concurrent requests can race to persist the same delivery.

Checkmate addresses this through:

1. An initial delivery-ID lookup.
2. A unique database constraint.
3. Transaction rollback on integrity failures.
4. A recovery lookup to determine whether another request completed the delivery.
5. A duplicate response when an existing run is found.

Recovery lookup failures are also handled explicitly so database errors do not become uncontrolled exceptions.

### Transaction management

A review run and its associated file reviews are persisted within a controlled transaction.

```mermaid
flowchart TD
    A["Begin Persistence"] --> B["Insert ReviewRun"]
    B --> C["Flush to Obtain Run ID"]
    C --> D["Insert FileReview Records"]
    D --> E["Commit Transaction"]

    B --> F["Persistence Error"]
    C --> F
    D --> F
    F --> G["Rollback"]
```

This prevents partially persisted review runs when an associated file-review insertion fails.

The current AI-review policy is all-or-nothing for a commit: if an AI review fails during processing, the workflow does not persist a partial set of successful AI reviews as a completed run.

### File filtering and review status

Checkmate records files that cannot be reviewed instead of silently ignoring them.

| Skip reason | Meaning |
|---|---|
| `unsupported_file_type` | File extension is not supported |
| `content_unavailable` | File content is missing or empty |
| `binary_file` | File contains binary content |

Runs distinguish between `completed` and `completed_with_skips`, making the outcome more transparent.

---

## 6. Docker and Infrastructure

<badge color="success">Containerized environment</badge>

Another major development was moving from manually coordinating local services to a Docker Compose environment.

The application now includes:

| Service | Responsibility |
|---|---|
| `api` | FastAPI application |
| `ollama` | Local LLM inference server |
| `ollama-model` | One-time model provisioning |

### Docker architecture

```mermaid
flowchart TD
    A["Docker Compose"] --> B["Checkmate API"]
    A --> C["Ollama Service"]
    A --> D["Model Initializer"]

    D --> C
    D --> E["Download qwen2.5-coder:3b"]
    E --> F["Initializer Completes"]

    F --> B
    B --> C
    B --> G["SQLite Database"]

    C --> H["ollama_data Volume"]
    G --> I["checkmate_data Volume"]
```

**Infrastructure improvements:**

- Python 3.14 slim Docker image.
- Containerized API service.
- Dedicated Ollama service.
- Automatic model download and provisioning.
- API startup dependency on successful model initialization.
- Persistent database and model volumes.
- Automatic Alembic migrations during API startup.
- Internal Docker networking between API and Ollama.

This makes the development environment more reproducible and reduces manual setup steps.

---

## 7. Engineering Quality and Maintainability

The implementation also incorporated the engineering improvements identified during manager reviews.

| Manager's improvement area | Checkmate implementation |
|---|---|
| Better separation of concerns | Service and repository architecture |
| Dependency management | Explicit dependency injection |
| Scalable database interaction | Async SQLAlchemy |
| Database version control | Alembic migrations |
| Large-file review handling | AST-aware code chunking |
| Better AI context | Repository-aware multi-file reviews |
| Typed application data | Pydantic models |
| Reliable webhook processing | Signature validation and duplicate protection |
| Error handling | Explicit exception translation and recovery |
| Observability | Structured logging and delivery tracking |
| Containerization | Dockerfile and Docker Compose |
| Reproducible AI setup | Automatic Ollama model provisioning |
| Automated quality assurance | pytest and Ruff |
| Continuous integration | GitHub Actions |
| Regression protection | Unit and integration tests |

### Additional engineering improvements

- GitHub API error handling for HTTP failures, connection failures, timeouts, and invalid JSON.
- Ollama service error handling and response validation.
- Separation of database initialization from application startup.
- Explicit rollback and transaction boundaries.
- Consistent JSON defaults and typed data structures.
- Testable service boundaries using mocked dependencies.
- Controlled handling of concurrent webhook recovery failures.

---

## 8. Testing and Continuous Integration

Testing was expanded alongside the architectural changes rather than being left until the end.

### Test coverage areas

| Area | What is tested |
|---|---|
| Webhooks | Event processing, duplicate handling, failure paths |
| GitHub client | API errors, timeouts, connection failures, invalid JSON |
| Ollama service | Review requests and response extraction |
| Code chunker | AST boundaries, fallback, line numbers, oversized code |
| Repository context | Related-file discovery and bounded context |
| Review service | Chunk orchestration and review aggregation |
| Review repository | Persistence, transactions, rollback, duplicate recovery |
| Logging | Structured logging behavior |
| Database | Async session and repository behavior |

### Latest verified quality gate

<details>
<summary><b>Expand final verification results</b></summary>

| Quality check | Result |
|---|---|
| Ruff lint | <b>Passed</b> |
| Ruff formatting | <b>49 files already formatted</b> |
| pytest | <b>61 passed</b> |
| Alembic consistency | <b>No new upgrade operations detected</b> |
| Git diff check | <b>Passed</b> |
| GitHub Actions | <b>Passed</b> |

Latest full test run:

```text
61 passed in 3.91s
```

Latest pushed implementation commit:

```text
1fa1aca fix: harden duplicate webhook recovery
```

</details>

### CI workflow

The GitHub Actions workflow runs:

```mermaid
flowchart TD
    A["Push / Pull Request"] --> B["Install Python Dependencies"]
    B --> C["Ruff Lint"]
    C --> D["Ruff Format Check"]
    D --> E["Run pytest"]
    E --> F["CI Passed"]
```

This ensures that new changes are checked automatically before integration.

---

## 9. API Endpoints

| Endpoint | Method | Description |
|---|---|---|
| `/health` | GET | Application health check |
| `/webhooks/github` | POST | Receives and processes GitHub push events |
| `/docs` | GET | Interactive FastAPI documentation |

---

## 10. Getting Started

### Prerequisites

- Git
- Docker Desktop and Docker Compose
- A GitHub repository with webhook configuration

For local Python development, Python 3.14 and Ollama are also required.

### Clone the repository

```bash
git clone https://github.com/aryadoshii-nusummit/checkmate-application.git
cd checkmate-application
```

### Configure environment

```powershell
Copy-Item .env.example .env
```

Configure the required GitHub webhook secret and other settings in `.env`.

### Start the application

```bash
docker compose up --build
```

Docker Compose provisions the services and required AI model.

Access the application:

| Resource | Address |
|---|---|
| API | `http://localhost:8000` |
| API documentation | `http://localhost:8000/docs` |
| Health check | `http://localhost:8000/health` |

Stop the environment:

```bash
docker compose down
```

Named volumes preserve database and model data across normal shutdowns.

---

## 11. Configuration and Review Output

The `.env.example` file documents the application's configurable settings, including:

- GitHub webhook secret and API configuration.
- Ollama endpoint, model, and timeout.
- Allowed branches.
- Review scope and review detail.
- Configured line limits.

### Review output

A review contains an overall summary, quality assessment, strengths, improvement areas, findings, and additional suggestions.

Findings are categorized by severity:

| Severity | Meaning |
|---|---|
| CRITICAL | Extremely serious issue |
| HIGH | Significant issue requiring attention |
| MEDIUM | Important issue that should be reviewed |
| LOW | Minor issue or improvement |
| INFO | Informational observation or suggestion |

Each finding includes supporting evidence, affected line numbers, impact, confidence, and a recommended correction.

AI-generated results are advisory and should be validated by developers before changes are made.

---

## 12. Current Project Status

<badge color="success">Core implementation verified</badge>

Checkmate has completed its major engineering implementation and verification milestones.

| Milestone | Status |
|---|---|
| GitHub webhook integration | Complete |
| Signature verification and filtering | Complete |
| Dependency injection and service separation | Complete |
| Pydantic models | Complete |
| Async SQLAlchemy migration | Complete |
| Alembic migration management | Complete |
| AST-aware code chunking | Complete |
| Repository-aware review context | Complete |
| Ollama AI integration | Complete |
| Docker and model provisioning | Complete |
| Structured logging | Complete |
| Duplicate delivery protection | Complete |
| Automated tests and CI | Verified |
| Documentation and final handover | Finalization |

### Repository

**GitHub:** [aryadoshii-nusummit/checkmate-application](https://github.com/aryadoshii-nusummit/checkmate-application)

**Development branch:** `feature/engineering-improvements`

---

## 13. Final Project Overview

Checkmate evolved from a basic webhook-driven AI review concept into a structured code-review platform with a strong engineering foundation.

The most significant developments were not just the addition of features, but the improvements to how the system processes, understands, validates, stores, and manages code reviews.

From asynchronous database operations and migration management to AST-aware chunking, cross-file context, dependency injection, containerization, and automated regression testing, each improvement addressed a specific limitation in the original implementation.

**Checkmate brings together automated code analysis, repository context, local AI inference, and reliable application architecture into one integrated development workflow.**

*Built with Python, FastAPI, GitHub, SQLAlchemy, Ollama, and a focus on engineering quality.*
