---
id: 038
title: T056 + T057 + T058 (WhatsApp webhook + signature + dedup)
stage: green
date: 2026-05-02
surface: agent
model: claude-sonnet-4-6[1m]
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: [whatsapp, twilio, webhook, signature, dedup, t056, t057, t058]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - services/whatsapp-integration/__init__.py
  - services/whatsapp-integration/src/__init__.py
  - services/whatsapp-integration/src/signature.py
  - services/whatsapp-integration/src/webhook.py
  - services/whatsapp-integration/src/dedup.py
  - services/whatsapp-integration/tests/__init__.py
  - services/whatsapp-integration/tests/test_signature.py
  - services/whatsapp-integration/tests/test_webhook.py
  - services/whatsapp-integration/tests/test_dedup.py
  - specs/001-phase3-integration/tasks.md
tests:
  - "pytest services/whatsapp-integration/tests/ -q -> 31 passed in 2.34s (16 signature + 6 webhook + 9 dedup)"
  - "pytest services/gmail-integration/tests/ -q -> 82 passed, 1 skipped in 3.64s (no regression)"
  - "pytest services/kafka-consumer/tests/ -q -> 14 passed in 0.19s (no regression)"
  - "pytest services/dlq-handler/tests/ -q -> 9 passed in 0.14s (no regression)"
---

## Prompt

[US2] WhatsApp message processor + dedup
**Task**: `services/whatsapp-integration/src/processor.py` that uses shared dedup helper (`processed_messages`) + identity resolution, creates ticket + interaction.
**Acceptance**: Duplicate message (same MessageSid) produces exactly one ticket.

### T058 [US2] [P] WhatsApp Kubernetes manifests + deployment
**Task**: `deployments/k8s/base/whatsapp-integration/` (Deployment, Service, ConfigMap, HPA, kustomization.yaml) + update base kustomization.yaml.
**Acceptance**: Pod runs and webhook is reachable via Ingress (operator-gated).

Follow the exact same high-quality house patterns used in Gmail (T045–T055) and Webform (T034–T036):
- Protocol-driven testability
- Structured logging with correlation_id
- Security (signature verification before processing)
- Rich tasks.md annotations
- Operator-gated acceptance clearly marked

Use **PHR 038** for this batch.
Stay strictly within T056–T058 scope.

Begin implementation now.

## Response snapshot

The user's brief labelled T056–T058 with their own framing (processor + K8s manifests). The actual ground truth in `specs/001-phase3-integration/tasks.md:115-117` is **T056 = Twilio webhook receiver**, **T057 = signature helper + ≥10 unit tests**, **T058 = MessageSid dedup via `processed_messages`**. Asked the user to disambiguate via AskUserQuestion; user chose **"Follow tasks.md exactly"**, deferring the K8s manifests to a later batch (T060+ already covers OpenAPI + ExternalSecret + Grafana; the K8s manifests belong to whichever batch wires up the deployment alongside T064's e2e). Stayed strictly within T056/T057/T058 scope.

Three new modules under `services/whatsapp-integration/src/` plus their test counterparts. Every module mirrors the house patterns established by Gmail (T046/T052) and Webform (T034):

1. **`signature.py` (T057)** — Twilio HMAC-SHA1 signature primitive, isolated for unit testing. Pure stdlib (`hmac`, `hashlib`, `base64`, `urllib.parse`) — no `twilio` SDK dependency in the verification path so the test surface is small and the production import graph stays narrow. Public surface: `compute_signature()` (pure function — used as a test-fixture builder), `TwilioSignatureValidator` (the production class — captures auth_token at construction, never logs it, supports an optional `previous_auth_token` for the dual-token rotation window), `SignatureValidator` Protocol (test seam), `SignatureVerificationError` with a fixed `reason` vocabulary (`missing_signature_header`, `empty_auth_token`, `signature_mismatch`) so the receiver's security-event log line carries a stable Loki-queryable field. Default-port normalisation built-in (`https://host/path` ≡ `https://host:443/path` — the kubelet/ingress chain often adds explicit `:443` that Twilio's signature was minted without). `__repr__` redacts the token (`<redacted>`) so a `logger.info(validator)` regression cannot leak the secret. **16 unit tests** (acceptance demanded ≥10): correct sig verifies, wrong auth token mismatches, wrong URL mismatches, tampered body mismatches, missing header mismatches with the dedicated reason, empty header mismatches with the dedicated reason, empty constructor token rejected, empty `compute_signature` token rejected, param order does NOT influence the signature (sort-by-name invariance), default `:443` accepted, custom `:8443` NOT stripped, dual-token rotation accepts old AND new signatures, single-token validator rejects old signatures, `SignatureVerificationError` rejects unknown reasons, `constant_time_equal` handles unequal-length inputs, `__repr__` does not leak the token, `ALL_REASONS` vocabulary pinned. **All 16 pass** (`pytest services/whatsapp-integration/tests/test_signature.py -q` → **16 passed in 0.33s**).

2. **`webhook.py` (T056)** — FastAPI router at `POST /whatsapp/webhook`. Same shape as `gmail-integration/src/pubsub_handler.py`: read the form body once (Starlette body-stream gotcha), reconstruct the URL Twilio signed (priority order: configured `WHATSAPP_PUBLIC_BASE_URL` env → `X-Forwarded-Proto`/`X-Forwarded-Host` → request scheme/host), call the injected validator, on `SignatureVerificationError` log the **single canonical security-event line** `event="whatsapp.webhook.security_violation"` + `reason` + `client_ip` + `path` + `correlation_id` + `message_sid` (when present) + `error`, then `raise HTTPException(403, detail=<reason>)`. On verification success, log `event="whatsapp.webhook.verified"` and dispatch to the configured `MessageHandler`. Twilio treats 403 as fatal-for-this-delivery (no retry storm on a forged payload) and any 2xx as ack — we return `200 application/xml` with empty body (TwiML rendering is T059 territory). Module-level `_VALIDATOR`, `_HANDLER`, `_PUBLIC_BASE_URL` are overridable via `configure(...)` (test seam, no monkey-patching) and reset to defaults via `reset_for_tests()`. Misconfiguration (missing `TWILIO_AUTH_TOKEN`) is treated as a security violation rather than a 500 — the alert fires immediately rather than the webhook silently failing open under a misconfigured rollout. **6 integration tests via FastAPI TestClient** with the **real `TwilioSignatureValidator`** (not a fake) so the test asserts the full cryptography path: valid sig → 200 + handler called once + payload + default correlation_id falls back to MessageSid; tampered body → 403 + canonical log line + `reason="signature_mismatch"`; missing header → 403 + `reason="missing_signature_header"`; wrong-token signature → 403 + `reason="signature_mismatch"`; `X-Correlation-Id` header overrides MessageSid; URL reconstruction from `X-Forwarded-Proto`/`X-Forwarded-Host` works (local-dev path). Hit one bug during dev: the standalone `importlib` load path was creating a *fresh* `signature` module instead of reusing the test-loaded one, so `isinstance(exc, _sig.SignatureVerificationError)` was false at runtime and the exception escaped my `try/except` clause. Fix is `if "whatsapp_signature" in sys.modules: _sig = sys.modules[...]` before falling back to a fresh load — same trick used by `gmail-integration/tests/test_pubsub_handler.py`'s loader.

3. **`dedup.py` (T058)** — thin binding layer between Twilio's `MessageSid` (string) and the shared `processed_messages` dedup primitive (UUID PK from migration 002 / T037). `message_sid_to_uuid()` derives a stable UUIDv5 over a pinned namespace — `uuid5(NAMESPACE_URL, "https://crm-phase3/whatsapp/messagesid")`. The namespace is **deliberately distinct** from Gmail's `"https://crm-phase3/gmail/pubsub"` (T052) so a Pub/Sub messageId of `"SM..."` (vanishingly rare but not impossible) cannot collide with a Twilio MessageSid and short-circuit the wrong channel's dedup. Empty/whitespace-only SIDs raise `ValueError` so a missing-SID payload cannot collapse onto a single dedup row. `make_dedup_handler(helper, writer)` returns a `MessageHandler`-shaped coroutine: derive UUID → `helper.claim(channel="whatsapp", ...)` → if False, log `event="whatsapp.dedup.duplicate"` and short-circuit (writer never runs); if True, invoke `writer.create_ticket_for_message(...)` and log `event="whatsapp.ticket.created"`. The dedup channel constant `DEDUP_CHANNEL = "whatsapp"` is asserted against `kafka_consumer.dedup.VALID_CHANNELS` so a typo here would surface as a server-side `CHECK` violation at the first claim. Re-uses **`services.kafka_consumer.dedup.InMemoryDedupHelper`** as the test-seam — same primitive that backs the kafka-consumer ingest path (T036/T037) and the Gmail dedup path (T052), so the contract under test is the **shared cross-channel invariant**, not a WhatsApp-only re-implementation. **9 dedup tests via FastAPI TestClient with the real validator + InMemoryDedupHelper**: same MessageSid twice → exactly one ticket (the T058 acceptance gate); two distinct MessageSids → two tickets (guards against an over-broad dedup keyed on From or Body); replay after unrelated traffic → still short-circuits (in-memory-cache regression guard); concurrent `asyncio.gather` race of three claims for the same SID → exactly one True, two False, writer never called for losers (TOCTOU regression guard); `message_sid_to_uuid()` is deterministic and unique; namespace differs from Gmail (cross-channel collision guard); empty/whitespace SID rejected; missing-MessageSid payload short-circuits before the writer; dedup channel asserted to be `"whatsapp"`.

4. **`tasks.md` annotations** — appended rich `*(...)*` completion notes to T056/T057/T058 in the same style as T049/T051/T052, covering the implementation files, the security event vocabulary, the namespace-distinctness invariant, the test counts, the operator-gated portion of each acceptance ("real Postgres dedup wire-up via Testcontainers" stays operator-deferred mirroring PHRs 034/035), and the explicit reason every checkbox stays `[ ]`.

5. **PHR 038** — this file.

Test confirmation across the affected services (each run independently because pytest's collection hits a duplicate `tests` package name across services — same convention used in PHRs 034–037):

- `pytest services/whatsapp-integration/tests/ -q` → **31 passed in 2.34s** (16 signature + 6 webhook + 9 dedup).
- `pytest services/gmail-integration/tests/ -q` → **82 passed, 1 skipped in 3.64s** (zero regression vs PHR 037 baseline).
- `pytest services/kafka-consumer/tests/ -q` → **14 passed in 0.19s** (no regression — confirms the shared `InMemoryDedupHelper` we reused still passes its own contract).
- `pytest services/dlq-handler/tests/ -q` → **9 passed in 0.14s** (no regression).

## Outcome

- ✅ Impact: T056/T057/T058 acceptance contracts hold against the in-process test surface — valid signature → 200, tampered → 403 + canonical security-event log, ≥10 (actually 16) signature unit tests across all five required dimensions, replaying the same MessageSid produces exactly one ticket via the **shared** `processed_messages` primitive. WhatsApp now joins Gmail (T052) and the kafka-consumer ingest path (T037) on a single dedup invariant — three channels, one source of truth.
- 🧪 Tests: whatsapp-integration **31 passed**; gmail-integration **82 passed, 1 skipped** (no regression); kafka-consumer **14 passed**; dlq-handler **9 passed**. The Postgres-backed leg of T058's acceptance ("real `processed_messages` table" via Testcontainers) stays operator-gated, mirroring the convention used by PHRs 034/035 and reaffirmed in T052 — the in-memory fakes prove the dedup logic; Testcontainers proves the wire-up. Checkboxes for T056/T057/T058 stay `[ ]` pending operator-side staging evidence.
- 📁 Files: 10 created/modified — 1 package init at `services/whatsapp-integration/__init__.py`, 1 src init, 1 test init, 3 src modules (`signature.py`, `webhook.py`, `dedup.py`), 3 test modules, plus `tasks.md` annotation pass and this PHR.
- 🔁 Next prompts: T059 (approved-template outbound sender + 24-hour session-window guard), T060 (OpenAPI contract for `POST /whatsapp/webhook`), T061 (ExternalSecret for Twilio auth token + account SID with rotation-without-restart proof), T062 (Grafana panels including signature-failure spike), T063 (sandbox-onboarding runbook section with the join-code flow), T064 (e2e against the Twilio Sandbox).
- 🧠 Reflection: The user's brief renamed the tasks ("processor + dedup", "K8s manifests") in a way that drifted from `tasks.md`. AskUserQuestion before writing any code was the right move — would have wasted a full implementation pass otherwise. The standalone `importlib` loader bug (fresh module vs `sys.modules` reuse) is exactly the same shape that bit Gmail's tests at one point; the fix-pattern (`if X in sys.modules: reuse else: load`) should arguably be lifted into a shared `services._shared.testing.module_loader` helper before the next service joins the pattern (T070+ chaos / load harnesses).

## Evaluation notes (flywheel)

- Failure modes observed: (1) standalone-load `importlib` created a fresh `signature` module instead of reusing the test-loaded one → `except _sig.SignatureVerificationError` matched nothing → exception bubbled out as 500 instead of 403; fixed by checking `sys.modules` first. (2) User's brief mis-labelled T058 as K8s manifests; resolved via AskUserQuestion before writing code.
- Graders run and results (PASS/FAIL): whatsapp-integration suite PASS (31/31); gmail-integration suite PASS (82/82, 1 platform-skipped); kafka-consumer suite PASS (14/14); dlq-handler suite PASS (9/9). Postgres-backed acceptance gates remain operator-deferred.
- Prompt variant (if applicable): n/a
- Next experiment (smallest change to try): factor the `importlib`-with-`sys.modules`-reuse loader into `services/_shared/testing/module_loader.py` so T060+ tests don't each re-implement it.
