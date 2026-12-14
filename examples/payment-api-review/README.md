# Checkmate – Payment API Security Review

## 1. Overview

This example demonstrates Checkmate's automated code review capabilities using a deliberately vulnerable FastAPI payment endpoint.

The purpose of this test is to evaluate how Checkmate identifies security vulnerabilities, input validation problems, and reliability concerns in application code, and how it communicates those issues through severity levels, affected line numbers, evidence, impact descriptions, and remediation recommendations.

The example uses a real GitHub push webhook to trigger an automated review. Checkmate retrieves the changed source file, processes it using its AI-powered review pipeline, and persists the resulting review.

> **Note:** The source code in this example is intentionally insecure and is intended exclusively for testing and demonstration. It must not be used in a production application.

## 2. Test Scenario

The test application implements a simple payment API using FastAPI.

It maintains demo order records and exposes a `/pay` endpoint that accepts payment details through a Pydantic request model.

The endpoint receives:
- An order ID.
- A payment amount.
- An optional discount percentage.
- A user ID supplied through an HTTP header.

The implementation deliberately contains several weaknesses, including insufficient authorization checks, untrusted payment amounts, missing discount validation, repeated payment processing, and sensitive transaction logging.

These issues provide a practical test case for evaluating Checkmate's ability to identify problems in application code.

## 3. Source Code

The complete source file reviewed by Checkmate is included in this folder:

[`payment_api_vulnerable_example.py`](./payment_api_vulnerable_example.py)

The file contains 74 lines and implements the intentionally vulnerable payment endpoint.

Keeping the original source alongside the review results allows the findings and affected line numbers to be inspected directly.

## 4. Review Execution

The review was triggered using the project's GitHub webhook simulation script:

```powershell
python .\scripts\send_github_commit_webhook.py
```

The script sends a simulated GitHub push event to the running Checkmate application.

### Execution details

| Attribute | Value |
|---|---|
| Repository | `aryadoshii-nusummit/checkmate-test` |
| Branch | `main` |
| Commit | `34a7c6b5d129024befbf8761b975fd6b6736fab0` |
| Commit title | `test: add vulnerable payment API for Checkmate review` |
| Changed file | `payment_api_vulnerable_example.py` |
| AI model | `qwen2.5-coder:3b` |
| HTTP response | `200 OK` |
| Review status | `accepted` |

### Review processing

The webhook triggered the following processing flow:

1. Checkmate received and accepted the simulated GitHub push event.
2. The application retrieved the commit information through the GitHub API.
3. The changed payment API source file was fetched.
4. The Review Service processed the source code.
5. The Ollama service performed the AI-powered analysis using `qwen2.5-coder:3b`.
6. The structured review results were persisted in the database.

### Processing result

| Metric | Result |
|---|---:|
| Files changed | 1 |
| Files reviewed | 1 |
| Files skipped | 0 |

The review completed successfully and the webhook returned HTTP 200.

## 5. AI Review Results

Checkmate classified the overall code quality as:

**NEEDS IMPROVEMENT**

The review identified three findings across security and correctness.

### Finding 1 – Insecure User Authentication

- **Severity:** CRITICAL
- **Confidence:** HIGH
- **Category:** Security
- **Affected lines:** 33, 34

**Evidence:**

`x_user_id: int = Header(...)`

**Problem identified:**

The application accepts a user ID through an HTTP header but does not verify whether that user actually owns the requested order.

**Potential impact:**

An attacker could manipulate the user ID header and attempt to pay for an order belonging to another user, potentially enabling unauthorized transactions.

**Checkmate's recommendation:**

Implement proper user authentication and authorization to ensure that only the intended user can pay for their own orders.

### Finding 2 – Insecure Input Validation

- **Severity:** HIGH
- **Confidence:** HIGH
- **Category:** Correctness
- **Affected lines:** 41–74

**Evidence:**

`request.order_id`, `request.amount`, `request.discount_percent`

**Problem identified:**

The application does not adequately validate the order ID, payment amount, or discount percentage before processing the payment.

**Potential impact:**

Manipulated input could result in invalid order processing, incorrect payment amounts, or unauthorized discounts, leading to incorrect transactions.

**Checkmate's recommendation:**

Implement proper input validation to ensure that submitted values are valid and within expected ranges.

### Finding 3 – Insecure Logging of Sensitive Information

- **Severity:** HIGH
- **Confidence:** HIGH
- **Category:** Security
- **Affected lines:** 62–67

**Evidence:**

`logging.info(...)`

**Problem identified:**

The application logs transaction information, including the order ID, payment amount, and user ID.

**Potential impact:**

Sensitive transaction information could be exposed through application logs, creating opportunities for misuse or financial fraud.

**Checkmate's recommendation:**

Implement proper logging practices that prevent sensitive transaction information from being exposed.

## 6. Additional Suggestions

In addition to the three findings, Checkmate provided the following recommendations:

- Consider using a secure payment gateway to handle transactions.
- Implement proper error handling and logging to handle exceptions and errors gracefully.

These suggestions complement the identified findings by highlighting broader improvements to payment processing and application reliability.

## 7. Screenshots – Actual Execution

The following screenshots show the actual terminal output produced during the successful review.

### 7.1 Review Overview

![Webhook execution and review overview](./screenshots/01-review-overview.png)

Shows the simulated webhook execution, repository and commit details, successful HTTP response, and review statistics.

### 7.2 Critical Authentication Finding

![Insecure user authentication finding](./screenshots/02-authentication-finding.png)

Shows Checkmate's critical authentication finding, including the evidence, affected lines, potential impact, and recommendation.

### 7.3 Input Validation Finding

![Insecure input validation finding](./screenshots/03-input-validation-finding.png)

Shows the high-severity input validation finding and the associated evidence and remediation recommendation.

### 7.4 Logging Finding and Additional Suggestions

![Sensitive logging finding and suggestions](./screenshots/04-logging-finding-and-suggestions.png)

Shows the sensitive logging finding and the additional suggestions generated by Checkmate.

## 8. What This Example Demonstrates

This test demonstrates the following capabilities of Checkmate:

- GitHub webhook-based review initiation.
- Automated retrieval of changed source files from a commit.
- AI-powered source code analysis using a locally hosted Ollama model.
- Identification and classification of security and correctness issues.
- Severity and confidence assignment.
- Identification of affected source-code line numbers.
- Evidence-based explanations of potential problems.
- Actionable remediation recommendations.
- Additional suggestions beyond individual findings.
- Persistence of completed review results.

## 9. Conclusion

The payment API example demonstrates Checkmate's end-to-end automated code review workflow using a deliberately vulnerable application.

The system successfully processed the GitHub webhook, reviewed the changed Python file, identified three findings, generated remediation recommendations, and persisted the completed review.

This example provides a reproducible demonstration of Checkmate's ability to analyze application code and communicate potential security and correctness issues in a structured format.

**Project:** Checkmate – AI-Powered Automated Code Review

## Automated GitHub Issue Results

**Test commit:** `095b6ba8401de935d53f580655bcf73e6ea54e22`

Checkmate successfully processed the payment API benchmark and generated GitHub issues from its review findings.

### Automatically Created Issues

1. [#7 ? Insecure User Ownership Verification](https://github.com/aryadoshii-nusummit/checkmate-application/issues/7)
2. [#8 ? Untrusted Input Handling](https://github.com/aryadoshii-nusummit/checkmate-application/issues/8)
3. [#9 ? Insecure Logging of Sensitive Information](https://github.com/aryadoshii-nusummit/checkmate-application/issues/9)
4. [#10 ? Uncontrolled Data Processing](https://github.com/aryadoshii-nusummit/checkmate-application/issues/10)
5. [#12 ? Enhancement: Secure Payment Processing Library](https://github.com/aryadoshii-nusummit/checkmate-application/issues/12)

A repeated review also produced issue #11 for a similar input-validation finding before semantic duplicate detection was added.

### GitHub Issue Screenshot

![Automatically created GitHub issues](screenshots/github-issues.png)

### GitHub Issues Created Automatically

Checkmate automatically generated GitHub Issues from the payment API review findings.

| Issue | Category | Finding |
|---|---|---|
| [#7](https://github.com/aryadoshii-nusummit/checkmate-application/issues/7) | Bug | Insecure User Ownership Verification |
| [#8](https://github.com/aryadoshii-nusummit/checkmate-application/issues/8) | Bug | Untrusted Input Handling |
| [#9](https://github.com/aryadoshii-nusummit/checkmate-application/issues/9) | Bug | Insecure Logging of Sensitive Information |
| [#10](https://github.com/aryadoshii-nusummit/checkmate-application/issues/10) | Bug | Uncontrolled Data Processing |
| [#12](https://github.com/aryadoshii-nusummit/checkmate-application/issues/12) | Enhancement | Secure Payment Processing Library |

**Bug ? Insecure User Ownership Verification (#7)**

![GitHub Bug Issue #7](screenshots/issue-7-bug-user-ownership.png)

**Enhancement ? Secure Payment Processing Library (#12)**

![GitHub Enhancement Issue #12](screenshots/issue-12-enhancement-payment-processing.png)

*Note: Issue #11 was generated during a repeated review before semantic duplicate detection was introduced. It represents a similar input-validation finding to issue #8.*
