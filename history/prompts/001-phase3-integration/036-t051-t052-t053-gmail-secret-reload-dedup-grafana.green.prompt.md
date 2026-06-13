---
id: 036
title: T051/T052/T053 Gmail secret reload + dedup test + Grafana panels
stage: green
date: 2026-04-29
surface: agent
model: claude-sonnet-4-6[1m]
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: [gmail, externalsecret, sighup, dedup, grafana, observability, sub-phase-4]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: history/adr/001-external-secret-store.md
  pr: null
files:
  - deployments/k8s/secrets/20-externalsecret-gmail.yaml
  - deployments/k8s/base/gmail-integration/deployment.yaml
  - services/gmail-integration/src/secret_reload.py
  - services/gmail-integration/tests/test_secret_reload.py
  - services/gmail-integration/tests/test_pubsub_dedup.py
  - observability/grafana/dashboards/channel-health.json
  - specs/001-phase3-integration/tasks.md
tests:
  - services/gmail-integration/tests/test_secret_reload.py (15 passed, 1 skipped on Windows-no-SIGHUP)
  - services/gmail-integration/tests/test_pubsub_dedup.py (5 passed)
  - services/gmail-integration/tests/ full suite (82 passed, 1 skipped in 6.53s; was 62/62)
---

## Prompt

```
/outbound rate + watch renewal events.**Acceptance**: Panels reflect data during smoke test.Use same house style as previous Gmail tasks and Grafana updates (T042). Create PHR 036 for this batch.Stay strictly in T051–T053 scope.Begin now.
```

(Implicit batch scope inferred from the phase-3 progress snapshot: T051 ExternalSecret + SIGHUP reload, T052 duplicate Pub/Sub push dedup test, T053 Grafana Gmail panels. Continuation of PHRs 034/035 against `specs/001-phase3-integration/tasks.md` Sub-phase 4.)

## Response snapshot

Three tasks delivered in one batch; no scope creep.

**T051 — ExternalSecret + SIGHUP reload.** ExternalSecret at
`deployments/k8s/secrets/20-externalsecret-gmail.yaml` already rendered all
four required keys; the live-rotation gap was that the pod consumed them
only via `envFrom` (boot-time bind, requires restart). Fix is two-pronged:
(1) `deployments/k8s/base/gmail-integration/deployment.yaml` adds a
`volumeMounts` projection of the rendered Secret as files under
`/var/run/secrets/gmail-integration/` (read-only, `defaultMode: 256` =
octal 0400, kubelet swaps atomically via symlink — no partial reads); (2)
new stdlib-only module `services/gmail-integration/src/secret_reload.py`
(220 LOC) provides `FileBackedRefreshTokenStore` (drop-in for
`EnvRefreshTokenStore`, re-reads file on every `load()`) and
`SecretReloader` (owns the SIGHUP handler, change-detection lock, and
post-reload callback list). Reload emits canonical structured log line
`event="gmail.oauth.token_rotated"` exactly when the value actually
changes. `install_signal_handler()` prefers asyncio
`loop.add_signal_handler` and falls back to `signal.signal`; on Windows
where `SIGHUP` is absent it returns False with a
`gmail.oauth.sighup_unavailable` warning so unit tests run on Windows
runners. Convenience constructor `reloader_from_mount()` and
`read_mounted_field()` round out the module so non-token consumers
(`PUBSUB_SERVICE_ACCOUNT_JSON`, client_id, client_secret) can also
prefer-file-then-env.

**T052 — duplicate-push dedup test.** New tests at
`services/gmail-integration/tests/test_pubsub_dedup.py` re-use
`services.kafka_consumer.dedup.InMemoryDedupHelper` so the dedup
contract under test is the **shared invariant** with the kafka-consumer
ingest path (T036/T037), not a gmail-only re-implementation. Pub/Sub
`messageId` is bridged to the UUID PK of `processed_messages` via
`uuid.uuid5(NAMESPACE_URL, "https://crm-phase3/gmail/pubsub")` —
deterministic across retries, never collides with application-domain
UUIDs (dedicated test pins this). Five tests: the T052 acceptance
gate (replay same envelope twice → `len(writer.rows) == 1`), an
over-broad-dedup guard (two distinct messageIds → two tickets), an
in-memory-cache regression guard (replay after unrelated traffic still
short-circuits), a TOCTOU concurrency guard (3 coroutines race; exactly
one wins via `asyncio.gather` wrapped in `asyncio.run` since
pytest-asyncio is not in the runner), and the deterministic-UUID test.
Real Postgres leg ("integration test with the real `processed_messages`
table") follows the same operator-gated convention as PHRs 034/035 — the
in-memory fakes prove the dedup logic, Testcontainers proves the
wire-up; the production path is a one-line `PostgresDedupHelper`
constructor swap because both implement the same Protocol.

**T053 — Grafana Gmail panels.** Three panels added to
`observability/grafana/dashboards/channel-health.json` (now 10 panels,
was 7; `version` 2 → 3; `description` updated). House style mirrors
T042 (`(T053)` suffix in titles, same `${DS_PROMETHEUS}` templating var,
same color/threshold conventions): **Panel 8** Gmail inbound msg/s via
`sum(rate(channel_messages_in_total{job="gmail-integration"}[5m]))`;
**Panel 9** Gmail outbound msg/s via the matching `_out_total`;
**Panel 10** (full-row) Gmail watch renewals + time-to-expiry — two
series sharing one axis: `increase(gmail_watch_renewals_total[1d])`
(emitted via Pushgateway from the T047 CronJob) plus
`max(gmail_watch_expiration_ms / 1000) - time()` (seconds remaining to
the current registration's expiry). Panel description spells out the
operational contract: schedule fires every 6 days so a healthy chart
shows one bar per 6-day window; a flat line for >7 days means the
registration has lapsed and the inbound channel will silently stop —
page on-call.

## Outcome

- ✅ Impact: Sub-phase 4 (Gmail) gains live-rotation security posture
  for the OAuth refresh token (no pod restart on rotation), a
  shared-invariant dedup contract for Pub/Sub redelivery (matches the
  kafka-consumer ingest path so the operational story is one shape),
  and Gmail-specific operational visibility on the channel-health
  dashboard. Tasks.md T051/T052/T053 carry rich completion notes; per
  house style their checkboxes stay `[ ]` pending operator-side
  evidence.
- 🧪 Tests: 15+5 new tests (1 skipped — POSIX-only SIGHUP test). Full
  gmail-integration suite **82 passed, 1 skipped in 6.53s** (was
  62/62). Zero regression across oauth/pubsub_handler/watch_renewer/
  history_checkpoint/outbound/pubsub_contract/secret_reload/
  pubsub_dedup. Dashboard JSON parses clean.
- 📁 Files: see frontmatter — 6 source/manifest/test/dashboard files +
  tasks.md update.
- 🔁 Next prompts: most likely **T054/T055 + back-fill operator
  evidence for T030–T053** or jump into Sub-phase 5 (WhatsApp) at
  **T056/T057/T058**. T054 is the staging-only e2e test (real Gmail
  creds) and T055 is the Gmail runbook entry — both straightforward
  follow-ons. Next PHR = **037**.
- 🧠 Reflection: The T051 design decision to keep `envFrom` *and* add
  the file mount (rather than ripping out `envFrom` entirely) was
  deliberate — it lets existing CronJobs (`watch_renewer`,
  `pii_backfill` if reused, future operator scripts) keep reading from
  env without code changes, while the long-lived pod opts into the
  reload path explicitly via `FileBackedRefreshTokenStore`. The T052
  decision to derive `processed_messages.message_id` from the Pub/Sub
  `messageId` via a phase-3-specific UUID5 namespace (rather than
  parsing the inner Gmail `historyId`) means the dedup is keyed on the
  broker's own delivery identifier — exactly what gets retried — so the
  contract is sound even if the inner payload is byte-identical between
  legitimate distinct deliveries.

## Evaluation notes (flywheel)

- Failure modes observed during implementation: (a) initial
  `defaultMode: 0o400` failed YAML safe_load (Python octal literal not
  YAML) — fixed to decimal `256` with a comment; (b) initial test file
  used `@pytest.mark.asyncio` then `await` calls but pytest-asyncio is
  not in the runner — refactored to sync test bodies wrapped around
  `asyncio.run()`, mirroring the kafka-consumer test pattern. Both
  caught locally before commit.
- Graders run and results: `python -m pytest services/gmail-integration/tests/`
  → PASS (82/82 + 1 platform-skip); `yaml.safe_load` on both updated
  manifests → PASS; `json.load` on `channel-health.json` → PASS (10
  panels, ids 1–10, all titles unique).
- Prompt variant (if applicable): N/A.
- Next experiment: when T054 lands the e2e gate, validate the
  channel_messages_{in,out}_total metrics actually emit from
  pubsub_handler / outbound — that's the missing live-data wiring that
  closes the T053 acceptance loop.
