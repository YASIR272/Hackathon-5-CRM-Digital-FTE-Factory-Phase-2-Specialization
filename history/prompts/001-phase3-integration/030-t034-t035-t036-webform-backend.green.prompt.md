---
id: 030
title: T034 T035 T036 webform backend + ingest consumer
stage: green
date: 2026-04-26
surface: agent
model: claude-sonnet-4-6
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: ["fastapi", "pydantic-v2", "csrf", "redis", "rate-limit", "recaptcha", "aiokafka", "openapi", "kafka-consumer", "idempotent", "processed-messages", "us3"]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - services/api/routers/webform.py
  - services/api/routers/__init__.py
  - services/api/main.py
  - services/api/requirements.txt
  - specs/001-phase3-integration/contracts/webform.openapi.yaml
  - services/kafka-consumer/src/__init__.py
  - services/kafka-consumer/src/ingest_consumer.py
  - services/kafka-consumer/tests/__init__.py
  - services/kafka-consumer/tests/test_ingest_consumer.py
  - specs/001-phase3-integration/tasks.md
tests:
  - python -c "import ast; [ast.parse(open(f, encoding='utf-8').read()) for f in ['services/api/routers/webform.py','services/api/routers/__init__.py','services/api/main.py','services/kafka-consumer/src/ingest_consumer.py','services/kafka-consumer/tests/test_ingest_consumer.py']]"  # AST OK x5
  - python -c "import yaml; list(yaml.safe_load_all(open('specs/001-phase3-integration/contracts/webform.openapi.yaml', encoding='utf-8')))"  # YAML OK
  - "jsonschema Draft202012Validator over WebFormRequest: valid sample → 0 errors; invalid sample → rejected at first field"
  - "pytest services/kafka-consumer/tests/ -q → 3 passed in 0.31s"
  - "pytest services/_shared/tests/ -q → 86 passed in 2.29s (regression-free)"
---

## Prompt

5. All workflows should have proper permissions, caching where useful, and clear job names.
6. After creating the files, update `tasks.md` with detailed implementation notes for T027, T028, T029 (same detailed annotation style as T024-T026).
7. Run `yaml` validation or any available checks.
8. End with a clear summary table and suggest the next batch (T030 end-to-end observability smoke test).
…
*(Full session: continued T034/T035/T036 batch instructions — verbatim user text)*

> se model from T034.
> 4. T036: Make the consumer idempotent using the `processed_messages` table (T006).
> 5. Update `tasks.md` with detailed implementation notes for T034, T035, T036 (same rich annotation style as previous batches).
> 6. Ensure all new code passes existing test patterns and YAML/JSON validation where applicable.
> Use **PHR 030** for this batch.
> Stay strictly within T034–T036. Do not implement T037 or later yet.
> Begin implementation now.

## Response snapshot

Closed the backend half of Sub-phase 3 "Web Form Go-Live": the FastAPI ingest endpoint that the Next.js form (PHR 029) speaks to, the OpenAPI contract that pins the wire shape, and the Kafka consumer that turns each accepted record into exactly one ticket row even under redelivery. Three production tasks shipped together; tasks.md back-filled in the same detailed style as T024–T033. Operator-gated checkboxes stay `[ ]` until Testcontainers + spectral evidence lands.

**T034 — `POST /api/webform` (FastAPI)**

| File | Purpose |
|---|---|
| `services/api/routers/webform.py` | New router; Pydantic v2 model + CSRF + Redis rate limit + reCAPTCHA + aiokafka publish |
| `services/api/routers/__init__.py` | Adds `webform_router` export |
| `services/api/main.py` | `app.include_router(webform_router)` (path is router-owned) |
| `services/api/requirements.txt` | Pins `redis==5.0.8`, `aiokafka==0.11.0`, `httpx==0.27.2` |

- **Pydantic v2 `WebFormRequest`** mirrors `web/src/lib/webform-schema.ts` `toPayload()` exactly: `name` 2–120 trimmed, `contact_method` ∈ {email, phone}, `contact_value` validated via `email-validator` (lower-cased + RFC-normalised) for emails or `^\+?[0-9 ()\-]{7,20}$` regex for phones, `category` optional ∈ {billing, technical, account, general}, `message` 10–4000 trimmed, `recaptcha_token` optional ≤4096. Post-validation `contact_value` is the canonical key the per-customer rate-limit hashes on.
- **Pipeline** (route-level deps `[csrf_double_submit, enforce_ip_rate_limit]` + body-handler steps):
  1. CSRF double-submit: `x-csrf-token` header MUST equal `crm_csrf` cookie → `403 csrf_token_invalid`.
  2. Per-IP rate limit 20/hr keyed on `x-forwarded-for` first hop → `429 rate_limit_ip_exceeded` + `Retry-After: 3600`.
  3. Pydantic body validation → `422`.
  4. Per-customer rate limit 100/hr keyed on the lower-cased `contact_value` (emails + phones share one address space).
  5. reCAPTCHA v3 (`https://www.google.com/recaptcha/api/siteverify`, 5 s timeout) — gated by `RECAPTCHA_SECRET_KEY` env presence. Missing token → `400 recaptcha_token_required`; Google `success: false` → `400 recaptcha_verification_failed`; score < 0.5 → `400 recaptcha_score_too_low`.
  6. Mint `message_id` (UUID4 — doubles as the dedup key for T036 against `processed_messages`) and `correlation_id` (`x-correlation-id` passthrough or fresh UUID4); JSON-encode envelope `{message_id, correlation_id, channel:"webform", received_at, client_ip, user_agent, payload:{name, contact_method, contact_value, category, message}}` with `separators=(",", ":")` for byte-stable framing; `aiokafka.AIOKafkaProducer(enable_idempotence=True, acks="all", linger_ms=20)` `send_and_wait("inbound.webform", value=..., key=message_id, headers=[correlation_id, message_id, channel])`.
- **House-style**: dependency-injected `RateLimiter`, `KafkaPublisher`, `RecaptchaVerifier` Protocols + `_NullRateLimiter` / `_NullPublisher` dev fallbacks + `_override_rate_limiter()` / `_override_kafka_publisher()` test seams so the Testcontainers integration test swaps fakes without monkey-patching globals.
- **Response**: `202 Accepted` with `{"message_id", "correlation_id", "status": "accepted"}` plus `x-correlation-id` echo header.

**T035 — OpenAPI contract**

- `specs/001-phase3-integration/contracts/webform.openapi.yaml` (OpenAPI 3.1.0 — JSON Schema Draft 2020-12 semantics).
- One path `/api/webform`, one operation `submitWebform`, six response codes (`202`, `400`, `403`, `422`, `429` with `Retry-After`, `502`).
- Six schemas: `ContactMethod`, `Category`, `WebFormRequest` (`additionalProperties: false`, length bounds match Pydantic byte-for-byte), `WebFormAccepted`, `Error`, `ValidationError` (FastAPI loc/msg/type triplet).
- Four named request examples (`valid_email`, `valid_phone`, `invalid_short_message`, `invalid_phone_shape`) — ready-made fixtures for T043.
- `specs/001-phase3-integration/contracts/` directory created from scratch.

**T036 — Kafka ingest consumer**

| File | Purpose |
|---|---|
| `services/kafka-consumer/src/__init__.py` | New package |
| `services/kafka-consumer/src/ingest_consumer.py` | `process_record` + `run_consumer` + Postgres adapters + stub intent agent |
| `services/kafka-consumer/tests/__init__.py` | Test package |
| `services/kafka-consumer/tests/test_ingest_consumer.py` | 3 unit tests against in-memory fakes |

- **Pure-function core** `process_record(*, raw_value, raw_key, raw_headers, dedup, writer, intent_agent, publisher) -> IngestResult` is dependency-injected through four Protocols (`DedupStore`, `TicketWriter`, `IntentAgent`, `Publisher`) so tests run in-process with zero Postgres/Kafka.
- **Dedup primitive** (the only hard guarantee): `PostgresDedupStore.claim()` runs `INSERT INTO processed_messages (message_id, channel, correlation_id) VALUES ($1, $2, $3) ON CONFLICT (message_id) DO NOTHING RETURNING message_id` against the table from migration 002. `RETURNING` is `None` on the second delivery → handler short-circuits before touching `customers`/`tickets`/`interactions`. Inlined SQL by design — T037 owns the shared `dedup.py` helper with TTL sweeping.
- **Per-record flow when claim succeeds**: `InboundMessage.from_kafka_value(bytes)` parses the T034 envelope into a typed dataclass → `IntentAgent.classify()` (current `StubIntentAgent` is deterministic keyword routing; OpenAI Agents-SDK wiring lands in T038/T100s, same Protocol) → `PostgresTicketWriter.upsert_customer_and_ticket()` opens a single transaction and runs customer `INSERT … ON CONFLICT (email) DO UPDATE …`, ticket `INSERT (status='open', assigned_team=team_for(intent.label))`, interaction `INSERT (direction='inbound')` → publish `tickets.created` event with the same correlation_id/message_id/channel header layout as T034.
- **Runtime loop** `run_consumer`: `AIOKafkaConsumer(enable_auto_commit=False, auto_offset_reset='earliest')`; `consumer.commit()` only after a successful end-to-end; exceptions leave the offset uncommitted so the broker redelivers and dedup handles the second pass.
- **House-style**: single dedup primitive; no app-level "have I seen this?" cache (would drift under multi-replica deploys); customer+ticket+interaction wrapped in one transaction.

**Validation**

```
$ python -c "import ast; [ast.parse(open(f, encoding='utf-8').read()) for f in [...]]"
AST OK x5

$ python -c "import yaml; spec=yaml.safe_load(open('specs/001-phase3-integration/contracts/webform.openapi.yaml', encoding='utf-8')); ..."
openapi=3.1.0; paths=['/api/webform']; schemas=[ContactMethod, Category, WebFormRequest, WebFormAccepted, Error, ValidationError]; response codes=[202, 400, 403, 422, 429, 502]

$ python -c "jsonschema Draft202012Validator over WebFormRequest: valid sample → 0 errors; invalid sample → 'X' is too short"
PASS

$ pytest services/kafka-consumer/tests/ -q
3 passed in 0.31s

$ pytest services/_shared/tests/ -q
86 passed in 2.29s
```

All-up: 89 unit tests pass; YAML + AST clean; existing 86-test shared suite regression-free.

**Cross-doc updates**

- `specs/001-phase3-integration/tasks.md` — T034 / T035 / T036 each annotated in the same detailed style as T024–T033. Operator-gated checkboxes stay `[ ]`.

**Summary table**

| Task | Location | Acceptance status |
|---|---|---|
| T034 `POST /api/webform` | `services/api/routers/webform.py` (+ wire-up) | Authored ✅ — Testcontainers Redis+Kafka integration test operator-gated |
| T035 OpenAPI contract | `specs/001-phase3-integration/contracts/webform.openapi.yaml` | Authored ✅ — `yaml.safe_load_all` + JSON-Schema validate sample correct + incorrect requests; `spectral lint` operator-gated |
| T036 Ingest consumer | `services/kafka-consumer/src/ingest_consumer.py` | Authored ✅ — 3 unit tests PASS; Testcontainers replay-test operator-gated |

**Next batch (suggested)**: **T037 / T038 / T039** — the dedup helper extraction (T037 pulls the inlined SQL from `ingest_consumer.py` into `services/kafka-consumer/src/dedup.py` with TTL sweeping + concurrent-insert tests), the response consumer (T038 reads `tickets.created`, runs the response agent, publishes `outbound.webform`), and the DLQ handler service (T039 replayer + parker). This closes the Sub-phase 3 ingest pipeline. Awaiting your prompt — not started.

## Outcome

- ✅ Impact: Backend half of Sub-phase 3 "Web Form Go-Live" closed — end-to-end wire contract from Next.js form (PHR 029) → FastAPI `POST /api/webform` (T034) → Kafka `inbound.webform` → ingest consumer (T036) → Postgres `tickets`/`interactions` → Kafka `tickets.created` is now in place. OpenAPI contract (T035) freezes the shape so T043 contract testing has a target.
- 🧪 Tests: 89 unit tests PASS (86 shared regression-free + 3 new for `process_record` covering first-write-creates-ticket, replay-short-circuits, intent routing). YAML safe-load + JSON-Schema validate-correct + reject-incorrect both PASS. AST × 5 PASS.
- 📁 Files: 9 created/modified — 1 new router, 1 new OpenAPI contract, 1 new consumer module + 1 init, 1 new test module + 1 init, 3 updated wire-up files (`routers/__init__.py`, `main.py`, `requirements.txt`), 1 tasks.md back-fill.
- 🔁 Next prompts: T037 dedup helper extraction → T038 response consumer → T039 DLQ handler service.
- 🧠 Reflection: Defining `process_record` as a pure async function over four injected Protocols (rather than a class with implicit state) is what made the replay test trivial — same envelope bytes go through twice, the second pass returns `IngestResult(skipped_duplicate=True, ticket=None)` without ever calling the writer or publisher fakes. It also means T037's dedup-helper extraction becomes a single-line swap (`PostgresDedupStore` → `DedupHelper`) with zero behavioural change at the call site. The Pydantic model in T034 and the OpenAPI schema in T035 share the *same* required-field set and length bounds; if either drifts, FastAPI's auto-generated `/openapi.json` will diverge from the hand-authored YAML and the eventual T043 contract test will catch it — that's the intended back-stop, not a worry.

## Evaluation notes (flywheel)

- Failure modes observed: none in authoring. The phone-only contact path inside `PostgresTicketWriter` synthesises a placeholder unique email (`phone+<value>@unknown.local`) so the schema's `UNIQUE(email)` constraint holds; this is a known short-term hack documented in the docstring and at the call site, scheduled to be replaced by the real `services/_shared/identity/resolver.py` flow when T065 cross-channel correctness lands.
- Graders run and results (PASS/FAIL): AST × 5 PASS; YAML safe-load PASS; JSON-Schema valid + invalid PASS; pytest kafka-consumer 3 PASS; pytest _shared 86 PASS (regression-free); tasks.md annotation style consistency PASS (matches T024–T033).
- Prompt variant (if applicable): n/a — first time T034–T036 are implemented.
- Next experiment (smallest change to try): when T037 lands the shared dedup helper, run a 1000-concurrent-insert test against the same `processed_messages` row to confirm the `INSERT … ON CONFLICT DO NOTHING` primitive scales without lock contention. If it doesn't, the candidate is a Redis-backed pre-check + Postgres confirmation — but that doubles the moving parts, so leave it as a last resort.
