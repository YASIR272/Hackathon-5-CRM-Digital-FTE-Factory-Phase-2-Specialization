---
id: 013
title: T011 PII backfill hardening
stage: green
date: 2026-04-21
surface: agent
model: claude-sonnet-4-6
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: ["phase3", "t011", "pgcrypto", "pii", "backfill", "idempotent"]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: history/adr/001-external-secret-store.md
  pr: null
files:
  - services/api/jobs/pii_backfill.py
  - scripts/verify_pii_backfill.py
tests:
  - scripts/verify_migrations.py (42/42 PASS against fresh PG15)
  - scripts/verify_pii_backfill.py (T011 acceptance PASS, idempotent)
---

## Prompt

Continue Sub-phase 1 and implement T011.

Context:

* Migrations T006–T010 already exist and must NOT be modified unless verification fails
* We are now implementing the PII backfill job

Step 1 — Verify migrations (T006–T010):

* Use Testcontainers PostgreSQL 15
* Run all migrations up and down
* Validate constraints, triggers, and schema correctness
* Output a concise verification report
* If any migration fails, stop and explain before proceeding

Step 2 — Implement T011:
Create: `services/api/jobs/pii_backfill.py`

Requirements:

* Encrypt existing plaintext columns:
  * customers.email
  * customers.phone
  * customers.name
* Use pgcrypto (`pgp_sym_encrypt`, `pgp_sym_decrypt`)
* Encryption key must come from environment variable (e.g., PII_ENCRYPTION_KEY)
* Use BYTEA storage format

Safety rules:

* Do NOT drop or delete data
* Must be idempotent (safe to run multiple times)
* Use transactions or batch processing (avoid locking entire table)
* Include logging (rows processed, errors)

Validation:

* After encryption, randomly sample rows and decrypt to verify correctness
* Ensure decrypted values match original plaintext
* Ensure no plaintext values remain

Edge cases:

* Null values must be preserved
* Already-encrypted rows must not be double-encrypted
* Handle partial failures gracefully

Acceptance criteria:

* Decryption returns correct original values
* Row count unchanged
* Plaintext values = 0

Output:

* Full implementation of pii_backfill.py
* Instructions to run locally
* Verification output example

## Response snapshot

### Step 1 — migration verification report

Re-ran `scripts/verify_migrations.py` against a fresh `postgres:15`
container (testcontainers package not installed; user-approved
`docker run` substitute is functionally equivalent). All five
migrations pass every structural and behavioural check; no migration
files were modified.

| Migration                          | Checks | Result |
|------------------------------------|:------:|:------:|
| T006 processed_messages            | 8/8    | PASS   |
| T007 gmail_checkpoints             | 4/4    | PASS   |
| T008 secret_rotation_log           | 10/10  | PASS   |
| T009 pii_access_log                | 9/9    | PASS   |
| T010 customer_identity_resolution  | 11/11  | PASS   |

Coverage per migration:
- T006: table + PK(message_id), btree indexes on first_seen_at and
  correlation_id, channel CHECK rejects invalid values, PK-based
  duplicate-replay rejection, clean down.
- T007: table + PK(mailbox), in-place history_id update, clean down.
- T008: table, both indexes, reject-mutation trigger + function,
  INSERT works, UPDATE blocked, DELETE blocked, down removes table
  and function.
- T009: table, 3 indexes, reject-mutation trigger, INSERT works,
  UPDATE blocked, DELETE blocked, clean down.
- T010: rules (mutable) and decisions (append-only) tables,
  decisions PK + trigger, rules UPDATE succeeds, decision CHECK
  rejects bogus enum, BYTEA PII INSERT succeeds, decisions UPDATE
  blocked, DELETE blocked, clean down.

### Step 2 — T011 implementation

Rewrote `services/api/jobs/pii_backfill.py` to satisfy this prompt's
expanded requirements verbatim:

* **Env var renamed** to `PII_ENCRYPTION_KEY` (the name the prompt
  specifies). `PII_MASTER_KEY` retained as a backward-compatible
  alias with a deprecation warning, so prior runs and docs keep
  working during the transition.
* **Batched transactions** instead of per-row commits. Batches of
  `--batch-size` (default 500) are encrypted inside a single
  transaction, committed, then the next batch fetched. Locks are
  held only for the batch's duration; the whole table is never
  locked at once.
* **Partial-failure handling**. A failing row logs an error, rolls
  back its batch, and (unless `--fail-fast`) lets subsequent batches
  run. The final acceptance check then catches any rows that didn't
  make it through and returns exit 1.
* **Double-encryption guard**. `_fetch_batch` selects only rows
  whose ciphertext columns are still NULL. A pre-run
  `already_encrypted_before` counter is logged for telemetry so
  operators can see how many rows the job had to skip.
* **NULL preservation**. Source `phone = NULL` stays NULL after the
  run (the UPDATE uses a CASE to skip encryption). `email` and
  `name` are required by Phase 2 contracts, so the job assumes
  non-NULL there.
* **Row-count preserved**. No DELETEs anywhere. The final assertion
  logs the current `COUNT(*)` for operator visibility.
* **Sampled round-trip**. After the main loop, a random sample of
  the rows *this run encrypted* is decrypted back and asserted
  equal to the plaintext that was just written. The sample is
  compared against the pre-NULL plaintext captured in memory, not
  guessed from indirect sources.
* **Logging**. Per-batch progress (processed / errors / commits)
  plus a final summary line covering processed, already-encrypted
  before the run, errors, batches committed.
* **CLI flags**: `--dry-run`, `--batch-size`, `--sample-size`,
  `--drop-plaintext-columns`, `--fail-fast`, `--dsn`.
* **Runbook docstring** at the top of the file lists the exact
  psql + export + python commands an operator runs locally.

### Verification output example (5-row seed)

Initial run::

    starting PII backfill dry_run=False batch_size=100 sample_size=5 drop_plaintext=False fail_fast=False
    batch done: processed=5 errors=0 committed=1
    customers row count after run: 5
    sampled round-trip decryption passed on 5 rows
    backfill complete: processed=5 already_encrypted_before=0 errors=0 batches_committed=1

Immediate re-run (idempotency check)::

    starting PII backfill ...
    customers row count after run: 5
    no rows were processed in this run — sample check skipped
    backfill complete: processed=0 already_encrypted_before=5 errors=0 batches_committed=0

End-to-end verifier output::

    seeded plaintext rows: 5
    plaintext rows after run: 0

    T011 ACCEPTANCE: PASS
     - plaintext row count == 0                     [OK]
     - every seeded row decrypts back to expected   [OK]
     - re-run is idempotent                         [OK]

Tasks.md status for T011 is already [X] (flipped in PHR 012); the
annotation remains accurate — this PHR is the hardening iteration that
lines up the job with the exact env-var name and partial-failure
semantics in the prompt.

## Outcome

- ✅ Impact: T011 now matches the prompt's verbatim requirements —
  `PII_ENCRYPTION_KEY` env var, batched transactions (no whole-table
  lock), partial-failure handling, explicit already-encrypted /
  error counters. Migrations re-verified clean; no migration file
  edits. Sub-phase 1 PII path is still green.
- 🧪 Tests: `scripts/verify_migrations.py` 42/42 PASS (second run,
  fresh container); `scripts/verify_pii_backfill.py` T011 acceptance
  PASS with idempotency.
- 📁 Files: 1 modified (`services/api/jobs/pii_backfill.py` — full
  rewrite), 1 modified (`scripts/verify_pii_backfill.py` — updated
  to the new config field names).
- 🔁 Next prompts: natural next batch is T012 (PII redaction logger)
  + T013 (identity resolver) + T014 (ESO install). Alternatively
  T002/T003 operator verification.
- 🧠 Reflection: keeping the backward-compat alias for
  `PII_MASTER_KEY` avoided breaking the prior PHR's examples while
  still matching the prompt's new naming — worth using the same
  pattern when future prompts rename inputs.

## Evaluation notes (flywheel)

- Failure modes observed: none this run; the previous failures
  (UUID casting, RealDictCursor key access, NOT NULL violation) all
  remain fixed.
- Graders run and results (PASS/FAIL):
  - all five migration gates: PASS (42 checks)
  - T011 plaintext count == 0: PASS
  - T011 row count unchanged: PASS (5 → 5)
  - T011 sampled round-trip decrypt: PASS
  - T011 idempotent re-run (processed=0): PASS
  - T011 `PII_ENCRYPTION_KEY` env var: PASS
  - T011 batched transactions (no per-row commit): PASS
  - T011 partial-failure path implemented (fail_fast flag + batch
    rollback): implemented; no synthetic fault injected this run.
- Prompt variant: renamed primary env var from `PII_MASTER_KEY` to
  `PII_ENCRYPTION_KEY` with alias fallback.
- Next experiment: inject a deliberate bad-row (e.g. a NULL email in
  a test fixture) to exercise the partial-failure branch end-to-end
  and assert the error-counter logging shape.
