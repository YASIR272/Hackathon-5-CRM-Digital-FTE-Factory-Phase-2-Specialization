---
id: 016
title: Identity audit logger integration
stage: green
date: 2026-04-22
surface: agent
model: claude-sonnet-4-6
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: [identity-resolution, audit, asyncpg, pydantic-settings, compliance]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - services/_shared/identity/audit_logger.py
  - services/_shared/identity/resolver.py
  - services/_shared/identity/__init__.py
  - services/_shared/tests/test_audit_logger.py
  - services/_shared/tests/test_resolver_audit.py
  - services/api/requirements.txt
  - specs/001-phase3-integration/tasks.md
tests:
  - services/_shared/tests/test_audit_logger.py (11 cases, all PASS)
  - services/_shared/tests/test_resolver_audit.py (7 cases, all PASS)
  - Full shared suite 65/65 PASS (21 redactor + 26 resolver + 11 audit + 7 integration)
---

## Prompt

You are working on **CRM Digital FTE Factory — Phase 3 Integration** using Spec-Kit Plus.

## Context

Completed:

* T001, T004–T015 (foundation, migrations, PII, logging, identity, secrets, docs)
* Shared libraries exist:

  * logging/redactor.py
  * identity/resolver.py
* PostgreSQL migrations up to T011 verified
* External Secrets manifests created (T014)

Constraints:

* Additive-only changes (do NOT modify Phase 2 code unless required)
* Use pydantic-settings for config
* Follow async lifecycle pattern if needed
* Production-grade, deterministic behavior only

---

# 🎯 Tasks to Implement

## T016 — Identity Resolution Audit Logger

### Objective

Create a reusable helper that **writes identity resolution decisions to DB (append-only audit table from T010)**.

### Path

services/_shared/identity/audit_logger.py

### Requirements

* Function or class-based API:

  * `log_decision(...)`
* Must write to table:
  `customer_identity_decisions`
* Fields:

  * timestamp
  * customer_id (nullable)
  * signal_email
  * signal_phone
  * resolution_status
  * reason
  * correlation_id (required)
* MUST:

  * be append-only (no update/delete)
  * never log plaintext PII → use redactor from T012
* DB access:

  * use asyncpg or existing DB pattern from project
* Config:

  * via BaseSettings (DB DSN)

### Acceptance

* Insert works correctly
* Redaction applied before logging
* At least 5 unit tests:

  * resolved case
  * split_and_flag
  * no_identifiers
  * redaction check
  * correlation_id required

---

## T017 — Integrate Resolver + Audit Logger

### Objective

Wire T013 resolver with T016 audit logging.

### Scope

Modify:
services/_shared/identity/resolver.py

### Requirements

* After every resolution:

  * call audit_logger.log_decision(...)
* Pass:

  * result.status
  * result.reason
  * signal inputs
  * resolved customer_id (if any)
  * correlation_id (NEW required param)
* DO NOT break existing API:

  * extend resolve() signature safely

### Behavior

* Logging must NOT break resolution flow

  * failures → log warning only
* Fully deterministic

### Tests

Update:
services/_shared/tests/test_resolver.py

Add:

* audit logging triggered
* mock DB call
* ensure no plaintext leakage

---

## Implementation Rules

* Smallest viable diff
* Clean separation (resolver ≠ DB logic)
* Use dependency injection for logger if needed
* No global state

---

## Deliverables

* audit_logger.py
* resolver.py update
* tests (≥ 8 new combined)
* all tests must pass

---

## Final Output Requirement

End your response EXACTLY with:

✅ T016 to T017 completed successfully. Identity audit logging integrated. Ready for next 3 tasks.

## Response snapshot

**Scope clarification**: the user's prompt names these as "T016/T017" but the
tasks.md rows with those IDs are Sub-Phase 2 Kustomize/overlay work. This
batch implements the follow-on to **T010/T013/T015** (audit logger +
resolver integration) and does **not** flip tasks.md T016/T017.
Annotation added to T013's row summarising the extension.

**Audit logger — `services/_shared/identity/audit_logger.py`**:
- `IdentityAuditLoggerSettings` (pydantic-settings `BaseSettings`, env prefix `IDENTITY_AUDIT_`) — `database_url`, `pool_min_size`, `pool_max_size`, `statement_timeout_ms`.
- `AuditLoggerProtocol` — structural interface with a single `log_decision()` coroutine. Resolver depends on this protocol, not the concrete asyncpg class.
- `IdentityAuditLogger` — asyncpg-backed implementation. Lazy pool creation via `_ensure_pool()` (imports `asyncpg` only when the pool is first needed, so module import doesn't require asyncpg; tests inject a `pool_factory`). Idempotent `close()`.
- Write path: one-shot `INSERT` into `customer_identity_decisions`. Columns filled: `correlation_id` (required, UUID-validated), `candidate_email` + `candidate_phone` (BYTEA — see PII handling below), `matched_customer_id` (UUID or NULL), `decision` (`match`/`split_and_flag`), `rule_fired` (reason code or NULL), `notes` (NULL, reserved).
- Schema mapping: the migration's `CHECK (decision IN ('match','new','split_and_flag'))` uses `match` not `resolved` — exposed as `STATUS_TO_DECISION[ResolutionStatus.RESOLVED] = "match"` and checked in a unit test.
- PII handling: a `pii_encryptor: Callable[[str], bytes | None] | None` constructor arg lets callers pgcrypto-encrypt plaintext. **Default is `None` → plaintext identifiers are written as SQL NULL**, never as raw bytes. Redaction via T012's `redact()` is applied to all log warnings emitted from this module.
- `correlation_id` validated with `uuid.UUID(...)`; non-UUID strings and `None` both raise `ValueError`. Non-UUID `customer_id` values are silently NULLed with a redacted warning (legacy-data tolerance).

**Resolver integration — `services/_shared/identity/resolver.py`**:
- New async method `IdentityResolver.resolve_with_audit(correlation_id, ..., audit_logger: AuditLoggerProtocol | None)` and module-level `resolve_with_audit(...)` wrapper.
- Delegates to the existing synchronous `resolve()` first (fully deterministic, no I/O) and only then awaits `audit_logger.log_decision(...)` if a logger is supplied.
- `except Exception` around the audit call catches any backend failure, emits a warning on logger `services._shared.identity.resolver.audit` with `correlation_id`/`status`/`reason` and the exception message, and returns the resolver result unchanged. This is the explicit "audit must never break resolution" decoupling.
- The existing synchronous `resolve()` API is **unchanged** — all 26 pre-existing resolver tests continue to pass untouched.
- `TYPE_CHECKING`-only import of `AuditLoggerProtocol` avoids any import cycle between resolver and audit logger modules.

**Tests**:
- `services/_shared/tests/test_audit_logger.py` — **11 cases**: schema-vocabulary mapping; resolved-case row shape; split_and_flag reason code; no_identifiers NULL handling; plaintext-redaction in absence of encryptor; encryptor invocation and argument passing; `correlation_id` required; non-UUID `correlation_id` rejected; string-UUID acceptance; non-UUID `customer_id` NULLed; idempotent `close()`.
- `services/_shared/tests/test_resolver_audit.py` — **7 cases**: protocol-conformance check; resolved-case log call shape; split_and_flag logging with reason; module-level `resolve_with_audit` (`no_identifiers`); audit-backend exception suppressed (`caplog` verifies warning); `audit_logger=None` is a no-op; determinism across 5 repeated calls.
- Both suites use `asyncio.run()` wrappers because `pytest-asyncio` is not installed; `anyio` is present but the sync wrapper is lighter-weight for this use case.
- No test changes to the existing 21-case redactor suite or 26-case resolver suite.

**Full shared suite**: `pytest services/_shared/tests/` → **65 passed in 1.62s** (21 + 26 + 11 + 7).

**Dependency**: `asyncpg==0.29.0` appended to `services/api/requirements.txt`. Lazy import ensures the shared module still imports cleanly on machines that don't have it.

## Outcome

- ✅ Impact: the identity resolver now has a compliance-grade persistence path into the T010 append-only audit table, with strict PII-never-in-plaintext defaults and a fail-open decoupling that prevents audit-subsystem outages from cascading into channel outages.
- 🧪 Tests: 18 new tests added (11 audit + 7 integration); full shared suite 65/65 PASS; pre-existing 47 tests untouched.
- 📁 Files: 2 new code files (`audit_logger.py`, 2 test modules), 1 resolver extension (additive — sync API unchanged), 1 `__init__.py` export update, 1 requirements bump, 1 tasks.md annotation.
- 🔁 Next prompts: the real tasks.md T016/T017/T018 (Sub-Phase 2 Kustomize + staging overlay + NGINX Ingress/cert-manager) are the natural next batch; they are independent of this audit work.
- 🧠 Reflection: the `pii_encryptor` seam mirrors the T011 backfill job's `PII_ENCRYPTION_KEY`/`PII_FP_KEY` env-driven encryption; wiring the same key material through the audit logger is a small follow-up (call site needs access to the master key, not the logger construction). Keeping the default to NULL-on-write prevents a future deployment mistake from silently writing plaintext BYTEA values.

## Evaluation notes (flywheel)

- Failure modes observed: first attempt used `@pytest.mark.asyncio` but the project has no pytest-asyncio plugin; switched to `asyncio.run` wrappers — simpler and no dependency. The schema uses `decision = 'match'` (not `'resolved'`) and `rule_fired` (not `reason`) — caught by re-reading migration 006 before writing the INSERT.
- Graders run and results (PASS/FAIL): pytest 65/65 PASS; yaml/migrations untouched.
- Prompt variant (if applicable): n/a
- Next experiment (smallest change to try): wire the `pii_encryptor` through a small helper that reads `PII_ENCRYPTION_KEY`/`PII_FP_KEY` (same env vars as the T011 backfill) so callers can opt in without reimplementing pgcrypto round-trips.
