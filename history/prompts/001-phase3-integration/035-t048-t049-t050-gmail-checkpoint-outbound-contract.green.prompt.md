---
id: 035
title: T048 T049 T050 Gmail Checkpoint Outbound Contract
stage: green
date: 2026-04-28
surface: agent
model: claude-sonnet-4-6
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: [phase3, gmail-integration, history-checkpoint, outbound, openapi-contract, T048, T049, T050]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - services/gmail-integration/src/history_checkpoint.py
  - services/gmail-integration/tests/test_history_checkpoint.py
  - services/gmail-integration/src/outbound.py
  - services/gmail-integration/tests/test_outbound.py
  - specs/001-phase3-integration/contracts/gmail-webhook.openapi.yaml
  - services/gmail-integration/tests/test_pubsub_contract.py
  - specs/001-phase3-integration/tasks.md
tests:
  - services/gmail-integration/tests/test_history_checkpoint.py → 9 passed in 0.68s
  - services/gmail-integration/tests/test_outbound.py → 15 passed in 1.83s
  - services/gmail-integration/tests/test_pubsub_contract.py → 10 passed in 5.08s
  - services/gmail-integration/tests/ (full suite) → 62 passed in 7.13s
---

## Prompt

**Task**: `specs/001-phase3-integration/contracts/gmail-webhook.openapi.yaml` for the Pub/Sub push endpoint (`POST /pubsub/push`).**Acceptance**: Valid + invalid payloads correctly accepted/rejected by the schema; contract test passes.Follow exact house patterns from T034–T036 (webform) and T037–T039 (dedup/DLQ). Use Protocols where testability helps. Keep operator-gated gates clearly marked.Use **PHR 035** for this batch.Stay strictly within T048–T050 scope.Begin now.

## Response snapshot

Strictly scoped to T048 + T049 + T050 within Sub-phase 4 (Gmail Channel).
Same dependency-injected Protocol + lazy-import + frozen-dataclass house
style as T036 / T045 / T046 / T047.

T048 — Resumable historyId checkpoint:

- `services/gmail-integration/src/history_checkpoint.py` exposes
  `Checkpoint` (frozen dataclass: `mailbox`, `history_id`),
  `CheckpointStore` Protocol (async `load` / `save`),
  `InMemoryCheckpointStore` (test seam, same monotonic guard as the
  Postgres impl so tests cover real behaviour), and
  `PostgresCheckpointStore` against migration 003's `gmail_checkpoints`
  table.
- Defense-in-depth monotonic-only guarantee: the upsert is
  `INSERT ... ON CONFLICT DO UPDATE WHERE EXCLUDED.history_id >=
  gmail_checkpoints.history_id RETURNING history_id` so the **DB**
  rejects backwards writes even if a buggy app caller skips the
  application-layer check; `RETURNING None` translates to
  `MonotonicityViolation`. Equal id explicitly allowed (replay-safe).
- `event="gmail.checkpoint.saved"` log on every successful Postgres
  save — operator-visible proof of the resume contract.

T049 — Outbound Gmail reply with thread preservation:

- `services/gmail-integration/src/outbound.py` owns header construction
  + `threadId` plumbing in **one** place because Gmail only renders
  the reply as part of the original conversation when **both**
  signals (RFC 5322 `In-Reply-To`/`References` + Gmail-side `threadId`)
  line up. Anywhere else the two signals will drift.
- `GmailSendClient` Protocol with `GoogleApiSendClient`
  (lazy-imports `googleapiclient.discovery.build` + uses
  `asyncio.to_thread` since googleapiclient is sync) and
  `InMemoryGmailSendClient` test double.
- Header rules deliberately stricter than RFC 5322: angle-bracket
  normalization always (strict mail clients do exact match), single
  `In-Reply-To` value (no ambiguity), `References` chain append +
  dedupe + start-of-thread initialise, fresh outbound `Message-ID`
  per reply (`<{uuid4hex}@{CRM_MESSAGE_ID_DOMAIN}>`), `Re: ` prepend
  with no double-prepending.
- **Thread-mismatch refusal** — if Gmail's response carries a
  different `threadId` than we sent, raise `RuntimeError` and emit
  `event="gmail.outbound.thread_mismatch"`. Silent orphan is exactly
  the bug T049 exists to prevent, so we crash-loop instead.

T050 — OpenAPI contract for `POST /pubsub/push`:

- `specs/001-phase3-integration/contracts/gmail-webhook.openapi.yaml`,
  OpenAPI 3.1.0 (aligns with JSON Schema 2020-12).
- **Path corrected from spec** — tasks.md said `/gmail/push` but the
  live T046 router is `/pubsub/push` (FastAPI prefix); the contract
  follows the runtime, not the placeholder.
- Mirrors the runtime Pydantic models (`PubSubEnvelope`,
  `PubSubMessage`, `GmailNotification`) plus a `PushAck` 200 schema
  (`status` ∈ {`dispatched`, `discarded`}) and a standard `Error`
  envelope. `additionalProperties: false` everywhere to catch silent
  field drift.
- Three example payloads anchor the contract: `valid_envelope` (full
  happy path), `malformed_data` (envelope-valid but `data` decodes to
  non-JSON — runtime acks `200 status=discarded`, NOT a security
  event), `missing_required_field` (envelope-invalid, asserts schema
  actually rejects bad input).
- Contract test at `services/gmail-integration/tests/test_pubsub_contract.py`
  is the binary T050 acceptance — loads the YAML, builds a JSON
  Schema validator with refs rewritten to `$defs`, asserts on **two
  parallel surfaces** (jsonschema + Pydantic). Two-surface check is
  the drift detector: if contract diverges from runtime, exactly one
  side fails and the test names which.

## Outcome

- ✅ Impact: T048 + T049 + T050 deliverables in place; gmail-integration
  service can resume cleanly across pod kills, reply on the same
  thread without breaking conversation continuity, and has a
  contract-test-anchored OpenAPI doc that proves runtime-spec
  alignment.
- 🧪 Tests: 62 passed in 7.13s across the gmail-integration suite
  (oauth: 11, pubsub_handler: 6, watch_renewer: 11, history_checkpoint:
  9, outbound: 15, pubsub_contract: 10). Zero warnings, zero
  regressions.
- 📁 Files: 6 new under `services/gmail-integration/` and
  `specs/.../contracts/`; `specs/001-phase3-integration/tasks.md`
  updated with dense T040-style notes for T048 + T049 + T050.
- 🔁 Next prompts: operator-side sandbox smoke for T049 (real Gmail
  reply lands in same thread); operator-side chaos pod-kill for T048
  (real GKE deployment + Pub/Sub redelivery); T051
  (`gmail-integration-externalsecret.yaml`) is the next sequential
  task in this sub-phase.
- 🧠 Reflection: the JSON Schema + Pydantic two-surface contract test
  is the highest-leverage piece of this batch — it converts every
  future change to either the spec OR the runtime models into a
  loud, named test failure rather than a silent drift. Worth
  replicating against the webform contract in a polish pass.

## Evaluation notes (flywheel)

- Failure modes observed: none on first run. The `importlib.util`
  + `sys.modules` registration pattern established in PHR 034 was
  applied preemptively to both new test files (`test_outbound.py`,
  `test_pubsub_contract.py`), avoiding the dataclass-resolution
  pitfall that bit T045 the first time. JSON Schema `$ref` resolution
  needed a small rewrite step (`#/components/schemas/X` →
  `#/$defs/X`) for `Draft202012Validator` to resolve locally without
  a network registry — handled by `_rewrite_refs()` helper in the
  contract test.
- Graders run and results (PASS/FAIL): pytest PASS (62/62 in the
  combined suite); JSON Schema + Pydantic two-surface contract test
  PASS; YAML safe_load PASS on the new OpenAPI doc.
- Prompt variant (if applicable): n/a
- Next experiment (smallest change to try): wire the `GmailOutboundSender`
  into the response-consumer (T038) outbound dispatch path so a single
  end-to-end test from `tickets.created` → Gmail reply runs entirely
  on in-memory fakes, proving the agent → outbound contract.
