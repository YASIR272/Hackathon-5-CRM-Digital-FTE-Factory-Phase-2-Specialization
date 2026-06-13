---
id: 033
title: T043 T044 Webform E2E and Runbook
stage: green
date: 2026-04-28
surface: agent
model: claude-sonnet-4-6
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: [phase3, web-form, playwright, e2e, chaos, runbook, T043, T044]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - tests/e2e/webform/submission.spec.ts
  - tests/e2e/webform/playwright.config.ts
  - tests/e2e/webform/package.json
  - tests/e2e/webform/tsconfig.json
  - tests/e2e/webform/README.md
  - docs/runbook.md
  - specs/001-phase3-integration/tasks.md
tests:
  - brace/paren/bracket balance check on submission.spec.ts (53/53, 140/140, 6/6) PASS
  - brace/paren/bracket balance check on playwright.config.ts (9/9, 1/1, 6/6) PASS
  - Live `npx playwright test` against staging — operator-gated
  - Runbook peer review — operator-gated
---

## Prompt

cess confirmation   - Checks that a ticket is created and a response is eventually sent   - Includes a chaos scenario (pod kill of ingest consumer) to prove resilience2. For T044: Add a clear, operator-friendly section in `docs/runbook.md` under `#webform` covering:   - Health checks   - Common failure modes (CSRF, rate limit, reCAPTCHA, Kafka, DLQ)   - Mitigation steps3. Update `tasks.md` with detailed implementation notes for T043 and T044 (same rich style as previous tasks).4. Keep everything consistent with existing patterns (correlation_id, CSRF, rate limiting, etc.).Use **PHR 033** for this batch.Stay strictly within T043–T044.Begin implementation now.

## Response snapshot

Strictly scoped to T043 + T044 within Sub-phase 3 (Web Form Go-Live).
Followed the same operator-evidence + rich tasks.md note pattern used in
PHRs 030–032.

T043 — Playwright E2E suite:

- `tests/e2e/webform/submission.spec.ts` ships two `test.describe` blocks:
  the golden path (`submit → confirmation → ticket → follow-up email`)
  and the chaos scenario (`submission survives mid-flight pod kill (no
  message loss)`). Selectors are pinned to verified element IDs in
  `web/src/components/SupportForm.tsx`; the proxy `202` shape matches
  the FastAPI `WebFormAccepted` model (T034) byte-for-byte; the chaos
  step uses `kubectl -n ${STAGING_NAMESPACE} delete pod` against the
  `app=kafka-consumer,role=ingest` label selector that the T018 manifests
  publish.
- The chaos test is `test.skip()`-gated on `RUN_CHAOS=1`; the mailbox-
  probe assertion is `test.skip()`-gated on `STAGING_MAILBOX_API` so
  partial staging environments still run the ticket-write half.
- Self-contained Node project under `tests/e2e/webform/` (own
  `package.json` / `tsconfig.json` / `playwright.config.ts` / `README.md`)
  so the Python e2e files at `tests/e2e/test_*.py` and the api/agents
  Python virtualenv stay clean.
- Synthetic addressing (`e2e-${randomUUID()}@<probe-domain>`) means the
  per-customer rate limit cannot trip across runs and the suite is
  naturally idempotent across replays.
- Validation: brace/paren/bracket balance check PASS on both authored
  TS files; live `npx playwright test` against staging remains
  operator-gated.

T044 — Runbook entry for the web form:

- `docs/runbook.md` did not exist before this batch — file scaffolded
  with on-call conventions (kubectl context defaults, placeholder
  shape, canonical `phase3-channel-health` Grafana dashboard) and a
  four-entry channel TOC; only `#webform` is filled in this batch, the
  other three are emitted as `<!-- TODO: filled by T064 polish -->`
  placeholders so the document is internally consistent.
- Webform section opens with a five-line ASCII flow diagram (Browser →
  Next.js `/support` → proxy → FastAPI → Kafka → ingest-consumer →
  Postgres → response agent → Gmail → customer inbox) and the SC-013
  SLO callout (`p95 < 3s`).
- Six health checks in dependency order (public reachability, backend
  reachability, Kafka topic health, consumer group lag, DLQ depth,
  end-to-end synthetic submit) — each command is copy-pasteable, every
  threshold matches the T039 alerter window so the runbook and the
  alert agree.
- Five distinct failure modes (CSRF, per-IP rate limit, per-customer
  rate limit, reCAPTCHA in three flavours, Kafka publish failure, DLQ
  depth climbing) — each with the structured Loki search, the
  underlying cause, the explicit Redis key the on-call inspects (which
  matches T034 source byte-for-byte), and a numbered mitigation
  playbook. Hot edits to application limits / reCAPTCHA threshold are
  explicitly forbidden — those changes need an ADR.
- Escalation ladder: L1 → L2 at 15 min or climbing DLQ; L2 → architect
  for structural failures with a forced reference to the OpenAPI
  contract (T035).
- Related-artefacts table closes the section with a one-click jump map
  to router (T034), contract (T035), ingest consumer (T036), dedup
  (T037), DLQ handler (T039), web form, K8s manifests (T040 + T041),
  Grafana panels (T042), and the E2E test (T043).

Tasks.md updated with the same dense completion-note style that
T040 / T041 / T042 ship with: every claim is grounded against a
specific file, line, or pinning the runbook against the source. Live
operator gates (staging Playwright run, runbook peer review) are
flagged explicitly so the checkboxes stay `[ ]` until evidenced.

## Outcome

- ✅ Impact: T043 + T044 deliverables in place; web-form path now has
  a published acceptance test (golden + chaos) and an on-call runbook.
- 🧪 Tests: brace/paren/bracket balance PASS on both authored TS files;
  live Playwright + runbook review remain operator-gated.
- 📁 Files: 5 new under `tests/e2e/webform/`, 1 new at `docs/runbook.md`,
  `specs/001-phase3-integration/tasks.md` updated.
- 🔁 Next prompts: operator-side staging Playwright run + runbook peer
  review; T045 (Gmail OAuth) is the next sequential task.
- 🧠 Reflection: keeping the Playwright project self-contained under
  `tests/e2e/webform/` avoided dragging the Node toolchain into the
  Python e2e namespace; runbook anchors `#gmail` / `#whatsapp` /
  `#dlq-handler` are pre-emitted so T064 polish lands without rewriting
  the channel TOC.

## Evaluation notes (flywheel)

- Failure modes observed: none — both deliverables authored cleanly on
  the first iteration; tasks.md edit landed exact-match against the
  pre-edit lines.
- Graders run and results (PASS/FAIL): TS structural balance PASS;
  every selector against `SupportForm.tsx` resolved; every Redis key in
  the runbook matched `services/api/routers/webform.py`.
- Prompt variant (if applicable): n/a
- Next experiment (smallest change to try): when staging is reachable,
  add a `--reporter=blob` mode to the Playwright config so the chaos
  run's trace can be sharded across CI workers without serialising the
  HTML report.
