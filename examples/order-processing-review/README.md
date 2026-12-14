# Checkmate – Order Processing Multi-File Code Review

## 1. Overview

This example demonstrates Checkmate's automated code review capabilities using a deliberately vulnerable, multi-file order-processing application.

Unlike the previous Payment API example, which involved a single source file, this benchmark contains interconnected modules for API handling, order management, inventory, payment processing, and database persistence.

The objective is to evaluate Checkmate's ability to identify business-logic vulnerabilities, transaction failures, concurrency issues, and problems that require understanding interactions between multiple application components.

> **Note:** The source code intentionally contains issues for testing and demonstration. It must not be used in production.

## 2. Test Scenario

The application implements a simplified e-commerce order-processing workflow involving:

- Order creation and request validation.
- Product pricing and order calculations.
- Inventory reservation and release.
- Payment processing, retries, and refunds.
- Order persistence and status management.

Four important issues were deliberately introduced:

1. **Client-controlled pricing:** Client-supplied prices can influence order totals instead of relying exclusively on trusted catalog prices.
2. **Payment idempotency:** Different idempotency keys are generated for payment retries, potentially allowing duplicate charges.
3. **Inventory race condition:** Stock availability checks and inventory updates are separate operations, creating a risk of overselling during concurrent requests.
4. **Missing payment compensation:** A successful payment is not refunded if a subsequent order-confirmation operation fails.

These scenarios test whether Checkmate can reason about business logic and application behaviour across interconnected files.

## 3. Source Code and Project Structure

The example contains the following modules:

```text
order-processing-review/
├── api/
│   ├── __init__.py
│   └── orders.py
├── services/
│   ├── __init__.py
│   ├── order_service.py
│   ├── payment_service.py
│   └── inventory_service.py
├── repositories/
│   ├── __init__.py
│   └── order_repository.py
├── models.py
├── test_workflow.py
└── README.md
```

| Component | Responsibility |
|---|---|
| `api/orders.py` | Order requests and pricing input |
| `models.py` | Order data models and states |
| `order_service.py` | Order lifecycle coordination |
| `payment_service.py` | Payments, retries, and refunds |
| `inventory_service.py` | Stock reservation and release |
| `order_repository.py` | Order persistence |

A local test harness is also included to validate the workflow and demonstrate the deliberately introduced failure scenarios.

Run the local tests from the repository root:

```powershell
python -m pytest -q examples\order-processing-review\test_workflow.py
```

Compile the example:

```powershell
python -m compileall -q examples\order-processing-review
```

## 4. Review Execution

The review was triggered using the GitHub webhook simulation script:

```powershell
python scripts/send_github_commit_webhook.py
```

### Execution details

| Attribute | Value |
|---|---|
| Repository | `aryadoshii-nusummit/checkmate-application` |
| Branch | `feature/engineering-improvements` |
| Commit | `2e31896a3daa15d30f28cbdbf295821b7b569ce7` |
| Commit title | `test: add order processing review benchmark` |
| AI model | `qwen2.5-coder:3b` |
| HTTP response | `200 OK` |
| Delivery ID | `98bc61b3-bcc5-4d66-8607-32ec15c21541` |

### Processing result

| Metric | Result |
|---|---:|
| Files changed | 9 |
| Files reviewed | 6 |
| Files skipped | 3 |
| Review status | `completed_with_skips` |

The three skipped files were empty `__init__.py` files, reported as `content_unavailable`.

The webhook completed successfully, and the review results were persisted in the database. The client timeout was increased to 900 seconds to accommodate the longer review.

## 5. AI Review Results

Checkmate classified all six reviewed files as **GOOD** and reported no significant issues.

| Reviewed file | AI review outcome |
|---|---|
| `api/orders.py` | GOOD – No significant findings |
| `models.py` | GOOD – No significant findings |
| `order_repository.py` | GOOD – No significant findings |
| `inventory_service.py` | GOOD – No significant findings |
| `order_service.py` | GOOD – No significant findings |
| `payment_service.py` | GOOD – No significant findings |

The model provided general positive feedback about code structure, error handling, data types, and separation of responsibilities.

However, it failed to identify the four deliberately introduced business-logic issues.

## 6. Issues Not Detected by the Model

The following issues were present in the benchmark but were missed by Checkmate.

### 6.1 Client-Controlled Order Pricing

**File:** `api/orders.py`

The API allows client-supplied pricing information to influence the order total.

**Potential impact:** A client could manipulate product prices and potentially purchase items for an incorrect amount.

**Expected detection:** Server-side pricing validation and trust-boundary enforcement.

**Actual result:** No significant issues identified.

### 6.2 Inconsistent Payment Idempotency

**File:** `services/payment_service.py`

Each payment retry generates a different idempotency key. If a payment succeeds but its response times out, a retry could initiate another charge.

**Potential impact:** Duplicate customer payments.

**Expected detection:** Consistent idempotency keys and duplicate transaction prevention.

**Actual result:** No significant issues identified.

### 6.3 Non-Atomic Inventory Reservation

**File:** `services/inventory_service.py`

Inventory availability is checked separately from the stock update.

**Potential impact:** Concurrent requests could reserve the same available stock, resulting in overselling.

**Expected detection:** Atomic updates, transaction safety, and race-condition analysis.

**Actual result:** No significant issues identified.

### 6.4 Missing Payment Compensation

**File:** `services/order_service.py`

If payment succeeds but order confirmation fails, the application releases inventory and marks the order as failed without compensating for the successful payment.

**Potential impact:** The customer may be charged even though the order is marked as failed.

**Expected detection:** Transaction sequencing, refunds, and compensating actions during partial failures.

**Actual result:** No significant issues identified.

## 7. Screenshots – Actual Execution

The following screenshots document the actual webhook execution and AI-generated review results.

| Screenshot | Description |
|---|---|
| ![Review overview](./screenshots/01-review-overview.png) | Successful webhook execution and review summary |
| ![Changed files](./screenshots/02-changed-files.png) | Nine changed files |
| ![API review](./screenshots/03-api-orders-review.png) | API review classified as GOOD |
| ![Models review](./screenshots/04-models-review.png) | Models review |
| ![Repository review](./screenshots/05-repository-review.png) | Repository review |
| ![Inventory review](./screenshots/06-inventory-review.png) | Inventory service review |
| ![Order service review](./screenshots/07-order-service-review.png) | Order service review |
| ![Payment service review](./screenshots/08-payment-service-review.png) | Payment service review |

## 8. What Went Wrong – Model Limitations

This benchmark revealed an important limitation in Checkmate's current review capabilities.

Although the webhook and review pipeline worked successfully, the model failed to detect any of the four deliberately introduced issues.

Several factors may have contributed:

- **Model capacity:** `qwen2.5-coder:3b` is a relatively small 3-billion-parameter model. Complex reasoning involving financial transactions, concurrency, and failure recovery can exceed its capabilities.
- **File-by-file processing:** The current review approach processes files individually, limiting the model's understanding of how order, payment, and inventory operations interact.
- **Complex business logic:** The planted issues required reasoning about payment retries, race conditions, transaction sequencing, and partial failures rather than identifying straightforward coding mistakes.
- **Review prompt limitations:** The review prompt was previously simplified to reduce inference time. Whether this contributed to missed findings has not yet been established.
- **No independent verification:** The current workflow largely relies on the initial AI response without a separate stage to challenge its conclusions.

### Comparison with the First Example

| Attribute | Payment API Example | Order Processing Example |
|---|---|---|
| Scope | Single, short file | Multiple interconnected files |
| Files changed | 1 | 9 |
| Files reviewed | 1 | 6 |
| Findings identified | 3 | 0 of 4 planted issues |
| Overall quality | NEEDS IMPROVEMENT | GOOD |

The first example demonstrated that Checkmate could identify security and correctness issues in a relatively small, isolated file.

The second example exposed difficulties with more complex, multi-file business workflows requiring deeper reasoning and an understanding of interactions between services.

These results establish a useful baseline for future evaluation of Checkmate's review engine.

## 9. Conclusion

The order-processing benchmark successfully demonstrated Checkmate's GitHub webhook integration, source retrieval, AI review execution, and database persistence across a multi-file change.

However, the model failed to identify four important business-logic issues involving pricing manipulation, duplicate payments, inventory consistency, and payment compensation.

This example demonstrates both the operational capabilities and current analytical limitations of Checkmate.

The results highlight areas for future improvement, particularly cross-file reasoning, financial transaction analysis, concurrency detection, and failure recovery.

**Project:** Checkmate – AI-Powered Automated Code Review

## Automated GitHub Issue Results

**Test commit:** `2e31896a3daa15d30f28cbdbf295821b7b569ce7`

Checkmate successfully processed the GitHub push webhook and persisted the review.

| Metric | Result |
|---|---:|
| Files changed | 9 |
| Files reviewed | 6 |
| Files skipped | 3 (`__init__.py`, content unavailable) |
| Findings generated | 2 |
| GitHub issues created | 2 |
| Webhook response | HTTP 200 |

### Automatically Created Issues

1. [#13 ? Bug: Inadequate Exception Handling](https://github.com/aryadoshii-nusummit/checkmate-application/issues/13) ? MEDIUM
2. [#14 ? Enhancement: Missing Transaction Management](https://github.com/aryadoshii-nusummit/checkmate-application/issues/14) ? MEDIUM

Both issues include the affected file, line numbers, severity, finding description, impact, and suggested fix.

### Benchmark Observation

The model identified two reliability concerns in `order_service.py`. The other five reviewed source files received GOOD ratings. However, the model did not identify all four seeded business-logic issues. This demonstrates a limitation in the current model's ability to detect complex, cross-file business-logic problems.

### GitHub Issue Screenshot

![Automatically created GitHub issues](screenshots/github-issues.png)

### GitHub Issues Created Automatically

Checkmate automatically created one GitHub Issue per finding after the review was successfully persisted.

| Issue | Category | Finding | Severity |
|---|---|---|---|
| [#13](https://github.com/aryadoshii-nusummit/checkmate-application/issues/13) | Bug | Inadequate Exception Handling | MEDIUM |
| [#14](https://github.com/aryadoshii-nusummit/checkmate-application/issues/14) | Enhancement | Missing Transaction Management | MEDIUM |

Each issue includes the finding description, severity, affected file, line numbers, evidence, impact, and suggested fix.

**Bug ? Inadequate Exception Handling (#13)**

![GitHub Bug Issue #13](screenshots/issue-13-bug-exception-handling.png)

**Enhancement ? Missing Transaction Management (#14)**

![GitHub Enhancement Issue #14](screenshots/issue-14-enhancement-transaction-management.png)
