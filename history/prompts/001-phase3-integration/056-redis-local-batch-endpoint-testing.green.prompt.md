---
id: 056
title: Redis Local Batch and Endpoint Testing
stage: green
date: 2026-06-02
surface: agent
model: claude-opus-4-8[1m]
feature: 001-phase3-integration
branch: main
user: YASIR272
command: (conversation — Technical Lead directive, Hybrid Option 3)
labels: ["redis", "helm", "local-testing", "api", "rate-limiting", "bugfix", "unit-tests"]
links:
  spec: null
  ticket: null
  adr: null
  pr: null
files:
 - services/api/config.py
 - services/api/database.py
 - deployments/k8s/overlays/local-testing/api-configmap.yaml
 - deployments/k8s/overlays/local-testing/api-secret.yaml
 - docs/local-redis-batch-checkpoint-2026-06-02.md
 - docs/staging-deployment-checklist.md
tests:
 - services/_shared/tests (86 passed)
 - services/kafka-consumer/tests (14 passed)
 - services/gmail-integration/tests (82 passed, 1 skipped)
 - services/whatsapp-integration/tests (79 passed, 1 skipped)
 - services/dlq-handler/tests (9 passed)
---

## Prompt

You are the Technical Lead.

Excellent work on the minimal local deployment! API + PostgreSQL working with migrations is a solid achievement.

**Decision: Go with Hybrid Approach (Option 3)**

**Next Actions (Priority Order):**

1. **Continue Local Testing (Short Batch)**
   - Deploy Redis using Helm (bitnami/redis, auth disabled)
   - Test key API endpoints manually (customers, tickets, health etc.)
   - Run available unit tests against the deployed API
   - Fix any remaining issues found

2. **After Local Batch**
   - Give updated local testing summary
   - List what is now validated
   - Prepare a "Staging Deployment Checklist" for real environment (T002 onwards)

3. **Recommendation for Real Staging**
   - Once local is stable, we will move to real staging cluster (AWS EKS or similar)

Start with Step 1 now (Redis + API endpoint testing).
Keep it practical and document any new findings.

## Response snapshot

Deployed `bitnami/redis` via Helm into `crm-staging` (standalone, auth disabled, no
persistence); service `redis-master:6379`, PING→PONG. Wired API via `REDIS_URL` in the
`api-config` ConfigMap (made canonical, removed stale duplicate from the Secret).

Found and fixed a DB-connection bug: `database.py` ignored the deployment's `DATABASE_URL`
and built the DSN from `postgres_*` defaults (`localhost`), so every DB-backed endpoint
500'd. Added `database_url` to `config.py` and `settings.database_url or <built>` in
`database.py`. Rebuilt `crm-phase3-api:local`, imported into the kind node via
`docker save | docker cp | ctr import` (kind CLI absent), restarted deployment.

Endpoint tests (port-forward): health 200; customers GET/POST 200; tickets GET/POST 200
with FK integrity; webform CSRF 403, validation 422. Redis rate limiting validated live —
`webform:rate:ip:*` / `:customer:*` keys present, IP counter incremented 2→4 with ~1h TTL.

Unit tests (per service, isolated): 270 passed, 2 skipped, 0 real failures. Combined run
needs `--import-mode=importlib`; 5 whatsapp async-loop teardown failures are cross-suite
bleed (pass 9/9 in isolation).

Two findings surfaced for the next batch: (A) demo CRUD write-path doesn't match the PII
migration (no `email_fingerprint`, plaintext email, dedup 409 never fires); (B) Kafka
unreachable from cluster locally (`localhost:9092`). Wrote checkpoint + staging checklist.

## Outcome

- ✅ Impact: Redis live; API↔DB bug fixed; CRUD + webform + 270 unit tests validated locally.
- 🧪 Tests: 270 passed / 2 skipped per-service; webform Redis path validated live (no unit test).
- 📁 Files: 2 code (config.py, database.py), 2 manifests, 2 docs.
- 🔁 Next prompts: resolve Finding A (PII write-path), wire real Kafka, promote to EKS.
- 🧠 Reflection: `/health` masked the DB outage — readiness should assert a real DB round-trip.

## Evaluation notes (flywheel)

- Failure modes observed: env var defined but unread (config drift); kind CLI absent → manual ctr import; MSYS path mangling; cross-suite asyncio loop bleed.
- Graders run and results (PASS/FAIL): unit suites PASS (per-service); endpoint smoke PASS.
- Prompt variant (if applicable): n/a
- Next experiment (smallest change to try): make API readiness probe do a real `SELECT 1` so DB misconfig is caught at rollout, not at first request.
