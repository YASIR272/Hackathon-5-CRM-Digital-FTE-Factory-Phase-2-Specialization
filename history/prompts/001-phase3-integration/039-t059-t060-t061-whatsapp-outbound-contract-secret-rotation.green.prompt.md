---
id: 039
title: T059 + T060 + T061 (WhatsApp outbound + OpenAPI contract + secret rotation)
stage: green
date: 2026-05-02
surface: agent
model: claude-sonnet-4-6[1m]
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: [whatsapp, twilio, outbound, session-window, openapi, externalsecret, secret-rotation, sighup, t059, t060, t061]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - services/whatsapp-integration/src/outbound.py
  - services/whatsapp-integration/src/secret_reload.py
  - services/whatsapp-integration/tests/test_outbound.py
  - services/whatsapp-integration/tests/test_webhook_contract.py
  - services/whatsapp-integration/tests/test_secret_reload.py
  - specs/001-phase3-integration/contracts/whatsapp-webhook.openapi.yaml
  - deployments/k8s/secrets/whatsapp-integration-externalsecret.yaml
  - specs/001-phase3-integration/tasks.md
tests:
  - "pytest services/whatsapp-integration/tests/test_outbound.py -q -> 12 passed in 0.42s"
  - "pytest services/whatsapp-integration/tests/test_webhook_contract.py -q -> 11 passed in 2.26s"
  - "pytest services/whatsapp-integration/tests/test_secret_reload.py -q -> 25 passed, 1 skipped in 0.69s (POSIX-only SIGHUP test skipped on Windows)"
  - "pytest services/whatsapp-integration/tests -q -> 79 passed, 1 skipped in 5.29s (full WhatsApp service suite, no regression)"
---

## Prompt

[US2] WhatsApp continuation — T059, T060, T061
**Tasks**:
- T059 [US2] [P] Approved session-template outbound sender `services/whatsapp-integration/src/outbound.py` honoring the WhatsApp 24-hour session window. **Acceptance**: integration test confirms outbound is suppressed (or uses an approved template) when session window is expired.
- T060 [US2] [P] OpenAPI contract `specs/001-phase3-integration/contracts/whatsapp-webhook.openapi.yaml` for `POST /whatsapp/webhook`. **Acceptance**: schema lints and validates representative payloads.
- T061 [US2] ExternalSecret populated for Twilio auth token + account SID at `deployments/k8s/secrets/whatsapp-integration-externalsecret.yaml`. **Acceptance**: rotation without restart verified.

Follow exact house patterns from Gmail (T045–T055) and previous WhatsApp tasks (signature, dedup).
- Protocol-driven, structured logging, security-first
- Rich tasks.md annotations
- Operator-gated items clearly marked

Use **PHR 039** for this batch. Stay strictly within T059–T061 scope. Begin now.

## Response

Implemented T059–T061 in three layered surfaces, each mirroring the Gmail
T049–T053 patterns. Total surface: 6 new files + 1 manifest + 1 contract +
tasks.md annotations.

### T059 — outbound sender with 24h session window guard

`services/whatsapp-integration/src/outbound.py` — encodes Meta's binding
24h customer-care policy at the call site. Three exit paths:
`send_freeform` inside an open session, `send_template` against an
approved HSM, or `suppress` with a structured reason. `SESSION_WINDOW =
timedelta(hours=24)` is a single-line policy constant. `Clock` Protocol +
`SYSTEM_CLOCK` make the time math testable without freezegun.
`SessionStore` Protocol + `InMemorySessionStore` are the test seam;
`record_inbound` is monotonic (out-of-order replays cannot artificially
close a still-open window). `OutboundReply` and `OutboundDecision`
dataclasses; `SessionWindowGuard.classify()` returns one of 5 reasons:
`within_session_window`, `window_expired_template_used`,
`window_expired_no_template`, `no_prior_inbound_template_used`,
`no_prior_inbound_no_template`. `TwilioSendClient` Protocol carries two
separate methods (`send_freeform` + `send_template`) so a static-analysis
sweep can prove no in-process branch leaks template fields onto a
freeform send. `InMemoryTwilioSendClient` returns `SM{uuid4().hex}` SIDs
for unit tests; `TwilioRestSendClient.from_env()` wraps the sync
`twilio.rest.Client` in `asyncio.to_thread`. `WhatsAppOutboundSender`
orchestrator threads classify→send→record back into the session store
(successful template send anchors a fresh window).

Canonical log vocabulary: `whatsapp.outbound.sent`,
`whatsapp.outbound.suppressed`, `whatsapp.outbound.send_failed`.

Tests: 12/12 passing — full 5×2 matrix (every classify reason × send-or-
suppress).

### T060 — OpenAPI contract + two-surface contract test

`specs/001-phase3-integration/contracts/whatsapp-webhook.openapi.yaml`
(OpenAPI 3.1.0, JSON Schema 2020-12). Encodes the wire format Twilio
actually sends: `application/x-www-form-urlencoded` body (NOT JSON).
Two reusable schemas: `TwilioWhatsAppInbound` (with regex patterns
`^SM[a-fA-F0-9]{32}$` for MessageSid, `^AC[a-fA-F0-9]{32}$` for
AccountSid, `^whatsapp:\+[0-9]{6,20}$` for From/To) + free-form
`additionalProperties: true`; `Error` envelope. Three documented
examples (`valid_text_message`, `media_message`, `missing_required_field`).
The 403 response enumerates the canonical 3-reason vocabulary
(`missing_signature_header` / `signature_mismatch` / `empty_auth_token`)
inline so the Loki alert query stays in lockstep with the receiver.

`services/whatsapp-integration/tests/test_webhook_contract.py` runs a
two-surface contract check: surface 1 is `jsonschema.Draft202012Validator`
over the schema + every example (catches schema-side drift); surface 2 is
the live FastAPI `TestClient` round-trip (catches receiver-side drift).
Includes a vocabulary-pin test that asserts the schema's 403 enum is
bit-equal to the receiver's `ALL_REASONS`.

Tests: 11/11 passing in 2.26s.

### T061 — ExternalSecret + SIGHUP-driven reload path

Two surfaces — Kubernetes side + process side — together delivering
"rotation without restart".

**Kubernetes side**:
`deployments/k8s/secrets/whatsapp-integration-externalsecret.yaml` —
`ExternalSecret` named `whatsapp-integration` against the
`aws-secrets-manager` `ClusterSecretStore`, refreshInterval 15m
(mirrors Gmail T051), `target.name: whatsapp-integration-secrets`. Three
data keys against upstream `crm-phase3/whatsapp-integration/twilio-auth`:
`TWILIO_AUTH_TOKEN` (primary), `TWILIO_PREVIOUS_AUTH_TOKEN` (cutover slot,
populated only during a rotation window), `TWILIO_ACCOUNT_SID`
(co-located so the outbound REST client has one rotation surface).

**Process side**:
`services/whatsapp-integration/src/secret_reload.py` — stdlib-only.
Public surface:
- `AuthTokenSnapshot` (frozen dataclass, redacted `__repr__`)
- `AuthTokenStore` Protocol + `FileBackedAuthTokenStore` (re-reads on
  every `load()`, no caching — kubelet's atomic symlink swap means
  partial reads are not possible)
- `SecretReloader` (owns SIGHUP handler + post-reload callback list;
  change detection keyed on **primary** token only; advances cached
  snapshot on every reload so a subsequent previous-slot change is
  observed; canonical `event="whatsapp.signature.token_rotated"` fires
  exactly once per rotation; callback failures logged with
  `whatsapp.signature.reload_callback_failed` and never kill the
  handler)
- `install_signal_handler()` — `loop.add_signal_handler` on POSIX,
  fallback to plain `signal.signal`, no-op on Windows
  (`whatsapp.signature.sighup_unavailable`)
- `reloader_from_mount()` + `read_mounted_field()` convenience helpers

Tests: 25 passing + 1 skipped (POSIX-only real-SIGHUP test). Includes
two end-to-end acceptance tests:
1. Operator rotates v1→v2 with previous=v1 in the cutover slot; the
   rebuilt `TwilioSignatureValidator` accepts BOTH old and new
   signatures — proves no-restart rotation works on the live signature
   path.
2. Cutover ends; operator advances v2→v3 and drops the previous slot;
   the rebuilt validator accepts v3 and rejects v1 — proves the
   cutover slot is correctly retired.

### Verification (per-service runs)

```
pytest services/whatsapp-integration/tests/test_outbound.py -q
  -> 12 passed in 0.42s

pytest services/whatsapp-integration/tests/test_webhook_contract.py -q
  -> 11 passed in 2.26s

pytest services/whatsapp-integration/tests/test_secret_reload.py -q
  -> 25 passed, 1 skipped in 0.69s

pytest services/whatsapp-integration/tests -q
  -> 79 passed, 1 skipped in 5.29s   (full service suite, no regression)
```

### House-style invariants honoured

- Protocol-driven test seams (Clock, SessionStore, TwilioSendClient,
  AuthTokenStore) — no monkey-patching, no module-global mutation in
  tests
- Single canonical structured-log vocabulary per concern
  (`whatsapp.outbound.*`, `whatsapp.signature.*`)
- Stdlib-only signal wiring with a graceful Windows fallback
- Redacted `__repr__` on every type that touches token material
- Two-surface contract testing (jsonschema lint + runtime round-trip)
  to defend against drift on either side
- Operator-gated items (Twilio sandbox / AWS Secrets Manager /
  Spectral lint) clearly marked in tasks.md; checkboxes stay `[ ]`
  pending operator evidence

### Acceptance (T059, T060, T061)

- **T059**: 5×2 decision matrix proves outbound is **suppressed**
  (or **uses an approved template**) when the session window is
  expired ✓
- **T060**: schema lints under `jsonschema.Draft202012Validator`
  AND validates the three representative payloads ✓
- **T061**: end-to-end test rebuilds the live
  `TwilioSignatureValidator` from a freshly-rewritten projected
  secret file without a process restart, and demonstrates dual-token
  acceptance during cutover + retirement of the previous slot at
  cutover end ✓

Three checkboxes remain `[ ]` pending operator evidence (Twilio
sandbox real send for T059, Spectral CLI lint for T060, AWS Secrets
Manager rotation drill for T061) — same convention as PHRs 034/035/
036/037/038.
