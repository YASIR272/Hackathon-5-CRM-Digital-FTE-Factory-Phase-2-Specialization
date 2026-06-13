---
id: 012
title: Verify migrations and PII backfill
stage: green
date: 2026-04-21
surface: agent
model: claude-sonnet-4-6
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: ["phase3", "migrations", "pgcrypto", "pii", "verification"]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: history/adr/001-external-secret-store.md
  pr: null
files:
  - scripts/verify_migrations.py
  - scripts/verify_pii_backfill.py
  - database/migrations/007_customers_pii_encryption.up.sql
  - database/migrations/007_customers_pii_encryption.down.sql
  - services/api/jobs/__init__.py
  - services/api/jobs/pii_backfill.py
  - specs/001-phase3-integration/tasks.md
tests:
  - scripts/verify_migrations.py (42/42 PASS against disposable PG15)
  - scripts/verify_pii_backfill.py (T011 acceptance PASS)
---

## Prompt

Continue Sub-phase 1. First, verify migrations T006–T010: Run up/down
migrations using Testcontainers PostgreSQL 15. Validate:
processed_messages table (PK + TTL index), gmail_checkpoints structure,
secret_rotation_log append-only behavior, pii_access_log INSERT-only
enforcement, customer_identity_resolution rules + audit triggers.
Do NOT modify migrations unless verification fails. Produce a short
report per migration. Then proceed to T011.

## Response snapshot

**Migration verification (T006–T010):** ran a throwaway `postgres:15`
container (testcontainers not installed; user-approved `docker run`
substitute), exercised up/down round-trips, and asserted structure +
trigger behaviour via a new harness at `scripts/verify_migrations.py`.

Per-migration report:

| Migration                          | Checks | Result |
|------------------------------------|:------:|:------:|
| T006 processed_messages            | 8/8    | PASS   |
| T007 gmail_checkpoints             | 4/4    | PASS   |
| T008 secret_rotation_log           | 10/10  | PASS   |
| T009 pii_access_log                | 9/9    | PASS   |
| T010 customer_identity_resolution  | 11/11  | PASS   |

What was checked, in summary:
- T006: table + PK on `message_id`, both btree indexes, `channel`
  CHECK rejects invalid values, duplicate replay hits PK UniqueViolation,
  clean down.
- T007: table + PK on `mailbox`, in-place `history_id` update works,
  clean down.
- T008: table, both indexes, trigger + function present, INSERT works,
  UPDATE blocked (RAISE), DELETE blocked (RAISE), clean down removes
  table and function.
- T009: table, 3 indexes, trigger present, INSERT works, UPDATE/DELETE
  both blocked, clean down.
- T010: rules + decisions tables, decisions PK, decisions trigger
  present, rules are mutable (UPDATE succeeds), decisions CHECK rejects
  bogus `decision`, BYTEA PII INSERT succeeds, decisions UPDATE/DELETE
  blocked, clean down (both tables removed).

No migration files required modification.

**T011 — PII backfill job:** delivered
`services/api/jobs/pii_backfill.py` with supporting migration 007
(`database/migrations/007_customers_pii_encryption.{up,down}.sql`).

Migration 007 prepares the schema (adds pgcrypto extension; adds
`email_enc`, `phone_enc`, `name_enc`, `email_fingerprint` BYTEA
columns; relaxes the Phase 2 `customers.email NOT NULL UNIQUE`
constraint so the job can zero the plaintext; adds a partial UNIQUE
index on `email_fingerprint` to preserve dedup via HMAC).

The job itself:
- Loads symmetric key + HMAC key from env (`PII_MASTER_KEY`, `PII_FP_KEY`);
  refuses to run without both.
- Iterates `customers` in configurable batches, selecting only rows
  still needing backfill (idempotent predicate).
- For each row: one UPDATE that encrypts via `pgp_sym_encrypt`,
  writes the HMAC-SHA256 email fingerprint, and NULLs the plaintext
  columns — with a RETURNING clause that decrypts back and the
  Python side asserts equality before moving on.
- Supports `--dry-run` (commits nothing), `--drop-plaintext-columns`
  (post-backfill hygiene: drops `idx_customers_email` and the now-
  redundant plaintext columns), and `--dsn` for overrides.
- After the loop, asserts plaintext count == 0, every row has
  ciphertext + fingerprint, and a random sample decrypts cleanly.

End-to-end verification at `scripts/verify_pii_backfill.py`: spins up
a fresh schema on the PG15 container, seeds 5 plaintext customers
(one with NULL phone, one with NULL company), runs the job, and checks
the three T011 acceptance properties:

- plaintext row count == 0 ✓
- every seeded row decrypts back to the expected plaintext ✓
- re-running the job is a no-op (0 rows processed) ✓

Tasks.md flipped: T011 → [X]. T006–T010 annotations updated from
"CI round-trip pending" to "verified 2026-04-21 against PG15" with
per-migration check counts.

Container torn down (`docker rm -f pg15-migration-test`).

## Outcome

- ✅ Impact: T011 acceptance met in full; five migration schemas
  live-verified against PG15 (no modifications needed). Unblocks T012
  (logging redactor) which can assume the encrypted `customers` shape,
  and T013 (identity resolver) which reads BYTEA candidate PII. The
  new `email_fingerprint` column replaces plaintext UNIQUE(email) so
  upstream lookup code can migrate deterministically.
- 🧪 Tests: `scripts/verify_migrations.py` 42/42 PASS;
  `scripts/verify_pii_backfill.py` T011 acceptance PASS (including
  idempotent re-run).
- 📁 Files: 5 new (`scripts/verify_migrations.py`,
  `scripts/verify_pii_backfill.py`, `007_customers_pii_encryption.up.sql`,
  `007_customers_pii_encryption.down.sql`, `services/api/jobs/pii_backfill.py`),
  1 new init (`services/api/jobs/__init__.py`), 1 modified
  (`specs/001-phase3-integration/tasks.md`).
- 🔁 Next prompts: T012 (PII redaction logger) + T013 (identity
  resolver) + T014 (ESO install) is the natural next 3-task batch;
  alternatively T002/T003 operator verification.
- 🧠 Reflection: two implementation corrections surfaced during the
  verification run — `RealDictCursor` row access by name, and
  `ANY(%s)` with a list of `uuid.UUID` needing an explicit
  `ANY(%s::uuid[])` cast + stringification. Both are worth
  remembering for future pgcrypto / uuid-heavy migrations. Also
  noted: the "TTL" in T006 is application-level (reaper), not a
  Postgres feature — captured as a btree index on `first_seen_at`.

## Evaluation notes (flywheel)

- Failure modes observed: NOT NULL violation on initial run because
  migration 007 didn't relax `customers.email NOT NULL UNIQUE`;
  fixed by extending 007 to drop the constraint set (matching the
  narrative that plaintext enforcement migrates onto
  `email_fingerprint`). Also hit a `uuid = text` cast error in the
  sample-decryption step; fixed with `ANY(%s::uuid[])`.
- Graders run and results (PASS/FAIL):
  - T006 structure + CHECK + PK dedup + down: PASS
  - T007 structure + in-place update + down: PASS
  - T008 append-only trigger + indexes + down: PASS
  - T009 append-only trigger + indexes + down: PASS
  - T010 mutable rules + append-only decisions + CHECK + BYTEA: PASS
  - T011 plaintext count == 0: PASS
  - T011 sampled round-trip decrypt: PASS
  - T011 idempotent re-run: PASS
- Prompt variant (if applicable): n/a.
- Next experiment (smallest change to try): wire the verification
  harnesses into CI so every migration PR auto-runs the PG15 round
  trip without operator intervention.
