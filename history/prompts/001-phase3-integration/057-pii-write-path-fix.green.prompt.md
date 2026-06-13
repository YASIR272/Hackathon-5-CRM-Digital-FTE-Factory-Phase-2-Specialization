---
id: 057
title: PII write-path fix and readiness probes
stage: green
date: 2026-06-03
surface: agent
model: claude-opus-4-8[1m]
feature: 001-phase3-integration
branch: save/local-redis-batch-2026-06-02
user: YASIR272
command: implementation batch (PII Finding A + readiness)
labels: ["pii", "encryption", "crud", "readiness", "phase3"]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: null
  pr: null
files:
 - services/api/config.py
 - services/api/crud.py
 - services/api/routers/health.py
 - services/api/tests/__init__.py
 - services/api/tests/conftest.py
 - services/api/tests/test_crud_pii.py
 - services/api/tests/test_health.py
 - deployments/k8s/base/api/deployment.yaml
 - deployments/k8s/overlays/local-testing/api-deployment.yaml
 - scripts/redeploy-local-pii.sh
tests:
 - services/api/tests/test_crud_pii.py (7 passed)
 - services/api/tests/test_health.py (5 passed)
 - services/_shared/tests/ (86 passed, no regression)
---

## Prompt

Ab task implementation phase start karo. Jitne bhi baki implementable tasks hain (especially code/config fixes), unko complete karo, phir testing finalize kar ke Phase 4 ki taraf move karenge.

Priority Tasks for this batch:

1. Fix PII Write-Path Gap (Finding A)
   - Update CRUD layer (services/api/crud.py and related) to properly handle PII encryption + email_fingerprint for deduplication as per migration 007.
   - Ensure create_customer returns 409 on duplicate (using fingerprint).
   - Make it consistent with Phase 3 PII requirements.

2. Any other missing implementation items
   - Check tasks.md for any remaining buildable tasks.
   - Improve readiness probe (real DB check).
   - Any other gaps found during local testing.

3. After Implementation
   - Rebuild API image, redeploy to local Kind.
   - Re-run endpoint + unit tests.
   - Give updated task count.
   - Prepare summary for moving to full testing / Phase 4.

Start with analyzing the current PII gap and begin implementation. Be thorough and maintain code quality.

## Response snapshot

Root-caused Finding A: crud.create_customer was still INSERTing plaintext name/email/phone and depending on the customers_email_key UNIQUE constraint that migration 007 DROPS — so post-007/backfill the write path (a) wrote plaintext into columns meant to be NULL, (b) never populated email_enc/phone_enc/name_enc/email_fingerprint, and (c) never raised 409 on duplicates.

Implemented dual-mode CRUD keyed on a new config.Settings.pii_enabled property (true only when both PII_ENCRYPTION_KEY/alias PII_MASTER_KEY and PII_FP_KEY are set):
- Encrypted mode: pgp_sym_encrypt for the three PII columns + hmac(:email,:fp_key,'sha256') fingerprint; plaintext columns NULL; 409 via uq_customers_email_fingerprint; RETURNING decrypts for the response; reads use COALESCE(pgp_sym_decrypt(...), plaintext) fallback. SQL idioms mirror the T011 backfill job.
- Plaintext fallback when keys absent (local dev without migration 007). User chose graceful fallback + deferred pii_access_log audit.

Readiness: split health into /livez (no DB), /readyz (SELECT 1 → 503 on failure), and aggregate /health (degraded on DB down). Wired probes into base + local-testing deployments.

Tests: added services/api/tests/ (12 tests, all pass) using a FakeSession that captures SQL shape + bind params in both modes incl. 409 dedup; shared suite 86/86 unchanged.

Image rebuild + Kind redeploy is operator-gated this session (Docker Desktop down, kind CLI not on PATH); captured turnkey path in scripts/redeploy-local-pii.sh including applying migration 007.

## Outcome

- ✅ Impact: PII write path now encrypts at rest + dedups on fingerprint (Constitution §V / FR-019); real readiness gating added.
- 🧪 Tests: 12/12 new API unit tests pass; 86/86 shared suite unchanged; AST + import + encrypted-mode smoke pass.
- 📁 Files: 4 modified (config, crud, health, base deployment), 1 overlay, 4 new test files, 1 redeploy script.
- 🔁 Next prompts: start Docker + kind, run scripts/redeploy-local-pii.sh, verify ciphertext at rest, then move to Phase 4.
- 🧠 Reflection: dual-mode keeps local dev unblocked while enforcing encryption wherever keys+007 exist.

## Evaluation notes (flywheel)

- Failure modes observed: host Python lacked email-validator (a pinned dep) — fixed with pip install; not a code defect.
- Graders run and results (PASS/FAIL): pytest API suite PASS (12); shared suite PASS (86); kustomize render PASS.
- Prompt variant (if applicable): n/a
- Next experiment (smallest change to try): live encrypted CRUD round-trip on Kind to confirm ciphertext-at-rest + 409.
