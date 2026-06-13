---
id: 058
title: Local Kind deploy + live PII verification + scorecard fix
stage: green
date: 2026-06-03
surface: agent
model: claude-opus-4-8[1m]
feature: 001-phase3-integration
branch: save/local-redis-batch-2026-06-02
user: YASIR272
command: final implementation batch (deploy PII fix + full testing toward Phase 4)
labels: ["pii", "deploy", "kind", "readiness", "scorecard", "phase3"]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: null
  pr: null
files:
 - tests/chaos/scorecard.py
 - docs/local-kind-testing-checkpoint-2026-06-03.md
 - specs/001-phase3-integration/tasks.md
tests:
 - services/api/tests/ (12 passed)
 - services/_shared/tests/ (86 passed)
 - services/gmail-integration/tests/ (82 passed, 1 skipped)
 - services/whatsapp-integration/tests/ (79 passed, 1 skipped)
 - services/kafka-consumer/tests/ (14 passed)
 - services/dlq-handler/tests/ (9 passed)
 - live endpoint smoke (probes + encrypted CRUD + 409 + ciphertext-at-rest) PASS
---

## Prompt

Ab baaki sab implementable tasks complete karo (code, configs, scripts, manifests, tests, docs — jo bhi locally ban sakta hai). Phir full testing karo, uske baad Phase 4 (Final Polish, Optimization, Deployment Readiness) ki taraf move karenge.

[Full task: review pending tasks.md, categorize A (local) vs B (live staging), execute all Category A, rebuild + redeploy to Kind, run full suite, mark completed with evidence, give final count, recommend Phase 4. Be honest about what can and cannot be done locally.]

## Response snapshot

Reviewed all 20 pending [ ] tasks in tasks.md. Honest categorization: every one is operational (live staging cluster, real external accounts, full observability stack, E2E, dress rehearsals, or the 24h gate) — none closable on a local single-node Kind cluster.

Confirmed live local state (Docker UP 27.2.0, kind-crm-phase3 up, api+postgresql+redis Running, migration 007 already applied incl. pgcrypto + uq_customers_email_fingerprint). The 22h-old api pod did NOT carry last session's PII fix, so deployed it:
- Rebuilt crm-phase3-api:local; loaded into the Kind node without the kind CLI via `docker save | docker cp | ctr -n k8s.io images import` (MSYS_NO_PATHCONV=1 to stop Git-Bash path mangling).
- Applied local-testing overlay (server dry-run clean) → rollout restart → new pod 1/1 Ready with PII env + /livez+/readyz probes.

Live verification (real, not simulated): POST /customers/ → 200 plaintext echo; row at rest has email IS NULL, email_enc/email_fingerprint populated, pgp_sym_decrypt round-trips (all `t`); duplicate → 409 via fingerprint unique index; GET decrypts. Probes: /livez alive, /readyz ready+database ok, /health ok.

Found + fixed a real bug during local testing: tests/chaos/scorecard.py crashed on Windows (cp1252 can't encode ✅/❌ in emit_json/emit_markdown) — pinned both to encoding="utf-8"; --dry-run now completes.

Full suite: 282 passed, 2 skipped across api/shared/gmail/whatsapp/kafka-consumer/dlq-handler.

Did NOT flip any [ ] checkbox — the deployed PII/readiness work is Finding A remediation, not one of the 20 operational T-numbers; flipping one on a local run would be dishonest. Recorded a dated checkpoint doc + a tasks.md reconciliation note instead.

## Outcome

- ✅ Impact: PII encryption-at-rest proven live; readiness gating real; cross-platform scorecard crash fixed. Deployment-readiness materially stronger.
- 🧪 Tests: 282 passed / 2 skipped + live smoke green + scorecard dry-run writes clean reports.
- 📁 Files: scorecard.py (utf-8 fix), new checkpoint doc, tasks.md note. (PII code shipped in PHR 057.)
- 🔁 Next prompts: Phase 4 — provision staging cluster (T002), then observability + E2E + dress rehearsals + 24h gate.
- 🧠 Reflection: with infra up, the highest-value local move was deploying + proving the undeployed fix, not manufacturing checkbox flips.

## Evaluation notes (flywheel)

- Failure modes observed: (1) kind CLI absent → ctr-import path; (2) Git-Bash path conversion broke docker exec → MSYS_NO_PATHCONV=1; (3) scorecard Windows codec crash → real fix.
- Graders run and results (PASS/FAIL): unit suites PASS (282); live encrypted CRUD + 409 + ciphertext-at-rest PASS; scorecard dry-run PASS (no crash).
- Prompt variant (if applicable): n/a
- Next experiment (smallest change to try): stand up staging cluster (T002) to unblock the observability + E2E chain.
