# Local Kind Cluster Testing — Session Checkpoint

**Date**: 2026-06-03
**Status**: ✅ PII write-path fix DEPLOYED & verified live; readiness probes live; scorecard Windows bug fixed
**Task Count**: 80/100 (unchanged — all 20 remaining `[ ]` tasks still require live staging / external accounts / the 24h gate; see honest rationale below)

---

## What changed this session

Continuation of the 2026-06-03 PII write-path batch (Finding A). The prior batch
authored the code but could not deploy (Docker Desktop was down). This session
Docker + Kind were **up**, so the fix was rebuilt, redeployed, and **verified live**.

### 1. PII write-path fix — deployed and proven at rest
- Rebuilt `crm-phase3-api:local` from `Dockerfile.api-local` carrying the dual-mode
  `crud.py`, `config.py` (`pii_enabled`), and the new probes.
- Loaded into the Kind node without the `kind` CLI (not on PATH):
  `docker save crm-phase3-api:local -o api.tar` →
  `docker cp api.tar crm-phase3-control-plane:/api.tar` →
  `MSYS_NO_PATHCONV=1 docker exec crm-phase3-control-plane ctr -n k8s.io images import /api.tar`.
- Applied `deployments/k8s/overlays/local-testing/` (adds `PII_ENCRYPTION_KEY` +
  `PII_FP_KEY` env + `/livez` `/readyz` probes) and `rollout restart deploy/api`.
- Migration 007 was already applied to the live DB (verified: `email_enc`,
  `phone_enc`, `name_enc`, `email_fingerprint` columns + `pgcrypto` extension +
  `uq_customers_email_fingerprint` unique index all present).

**Live verification (new pod `api-55f47d564f-...`, image `crm-phase3-api:local`):**

| Check | Evidence |
|-------|----------|
| `POST /customers/` (encrypted mode) | `200` + plaintext echoed in response |
| Duplicate email | `409 "Customer with email '…' already exists"` via fingerprint unique index |
| email plaintext column | `NULL` (`plaintext_null = t`) |
| `email_enc` populated | `t` |
| `email_fingerprint` populated | `t` |
| `pgp_sym_decrypt(email_enc, key) == original` | `t` (round-trip matches) |
| `GET /customers/` | returns decrypted plaintext, not BYTEA; COALESCE fallback resolves pre-encryption rows |

### 2. Readiness / liveness probes — live
- `/livez` → `{"status":"alive"}` (no DB dependency)
- `/readyz` → `{"status":"ready","database":"ok"}` (real `SELECT 1`; returns 503 on DB loss)
- `/health` → aggregate, reports `database: ok|unreachable` and `degraded` on DB down
- Deployment probes flipped from `/health` to `/livez` + `/readyz`; pod reaches `1/1 Ready`
  through the new readiness gate.

### 3. Scorecard harness — Windows UnicodeEncodeError fixed (new finding)
`tests/chaos/scorecard.py` crashed on Windows when writing the markdown report:
`open(output_file, "w")` used the cp1252 default codec, which cannot encode the
✅/❌ status glyphs → `UnicodeEncodeError`. Fixed both `emit_json` and
`emit_markdown` to `open(..., encoding="utf-8")`. Dry-run now writes both
reports cleanly. (This matters because the on-call team may run the scorecard
from a Windows laptop during the 24h gate.)

---

## Test results (this session)

| Suite | Result |
|-------|--------|
| `services/api/tests/` | 12 passed |
| `services/_shared/tests/` | 86 passed |
| `services/gmail-integration/tests/` | 82 passed, 1 skipped |
| `services/whatsapp-integration/tests/` | 79 passed, 1 skipped |
| `services/kafka-consumer/tests/` | 14 passed |
| `services/dlq-handler/tests/` | 9 passed |
| **Total** | **282 passed, 2 skipped** |

Plus: live endpoint smoke (probes + encrypted CRUD + 409 + ciphertext-at-rest) all green;
scorecard `--dry-run` runs to completion (writes JSON + markdown without crashing).

---

## Why the task count is still 80/100 (honest accounting)

The 20 remaining `[ ]` tasks are **all genuinely operational** and cannot be
closed from a local single-node Kind cluster:

- **T002, T003** — real staging cluster (≥32 vCPU / 3 nodes) + real Google Workspace /
  Twilio Sandbox / OpenAI account smoke pings.
- **T018, T030, T067** — NGINX Ingress + cert-manager + the full Tempo/Loki/Grafana
  observability stack (none deployed in this local Kind).
- **T052, T054, T064, T065, T066** — E2E against real external credentials + probe sidecars.
- **T079–T081** — 1h / 4h / 8h dress rehearsals.
- **T084–T086, T088–T090** — the 24-hour production gate (artifacts ready; run pending).
- **T099** — `v3.0.0` tag at the gate-passing commit.

The PII write-path + readiness work verified here is **Finding A remediation** from
local testing (tracked in PHR 057 + the `phase3_pii_writepath_batch` memory), not one
of the 20 pending T-numbers, so no `[ ]` checkbox is flipped. Flipping an operational
task on the strength of a local run would be dishonest.

---

## Recommendation: proceed to Phase 4

Local deployment-readiness is now materially stronger than at 2026-06-01:
encryption-at-rest is proven end-to-end, readiness gating is real, and a
cross-platform crash in the gate scorecard is fixed. The remaining work is
**execution against live infrastructure** — exactly Phase 4 (Testing + Chaos Gate +
Production Readiness). Next concrete step is provisioning the staging cluster
(T002) so the observability + E2E + dress-rehearsal chain can begin.
