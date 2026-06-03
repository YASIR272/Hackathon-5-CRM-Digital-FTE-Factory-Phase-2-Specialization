# Local Testing — Redis Batch Checkpoint

**Date**: 2026-06-02
**Status**: ✅ Redis deployed · API↔DB wiring fixed · endpoints + unit tests validated
**Approach**: Hybrid (Option 3) — finish local validation, then move to real staging (EKS)
**Task Count**: 80/100 (unchanged — remaining 20 require live staging)

---

## 1. What This Batch Did

1. Deployed **Redis** via Helm (`bitnami/redis`, standalone, **auth disabled**, no persistence) into `crm-staging`.
2. Wired the API to Redis via `REDIS_URL` in the `api-config` ConfigMap (made canonical; removed the stale duplicate from the Secret).
3. Manually tested key API endpoints (health, customers, tickets, webform).
4. Fixed a **DB-connection bug** that made all DB-backed endpoints return HTTP 500.
5. Ran the available unit-test suites (per service).
6. Surfaced two integration findings (PII write-path, Kafka bootstrap) for the next batch.

---

## 2. Current Cluster State

- **Cluster**: `kind-crm-phase3` · **Namespace**: `crm-staging`
- **PostgreSQL**: Helm `postgresql` (PG 18.4), `1/1 Ready`, DNS `postgresql.crm-staging.svc.cluster.local:5432`
- **API**: Deployment `api` (`crm-phase3-api:local`), `1/1 Ready`
- **Redis** *(new)*: Helm `redis` (standalone), `1/1 Ready`
  - Service DNS: `redis-master.crm-staging.svc.cluster.local:6379`
  - Auth: **disabled** (local only) · Persistence: **off**
  - `REDIS_URL=redis://redis-master.crm-staging.svc.cluster.local:6379/0`

> ⚠️ After a Docker Desktop restart, the kind control-plane and both stateful pods restart and take ~1–2 min to pass probes. This is expected; wait for `1/1` before testing.

---

## 3. Bug Fixed — API ignored `DATABASE_URL`

**Symptom**: `GET/POST /customers` and `/tickets` → `HTTP 500 {"detail":"Internal server error"}`.
`/health` returned 200 (it doesn't meaningfully touch the DB).

**Root cause**: `services/api/database.py` built the connection string from the discrete
`settings.postgres_*` fields, which default to `localhost:5432`. The deployment provided
`DATABASE_URL=postgresql://…@postgresql.crm-staging…`, but **no code read it** — so the pod
tried `localhost:5432`, got `Connection refused`, and every DB call 500'd.

**Fix** (12-factor-correct; also what staging/prod need):
- `services/api/config.py` — added `database_url: Optional[str] = None`.
- `services/api/database.py` — `DATABASE_URL = settings.database_url or <built-from-postgres_*>`.

Rebuilt `crm-phase3-api:local`, imported into the kind node, restarted the deployment.

> **kind CLI note**: the `kind` binary was not on PATH this session. Image was loaded via:
> `docker save … > tar` → `docker cp tar node:/` → `docker exec node ctr --namespace k8s.io images import …`
> (MSYS path mangling avoided with `//path` + `MSYS2_ARG_CONV_EXCL='*'`).

---

## 4. Endpoint Test Results (via `kubectl port-forward svc/api 18000:8000`)

| Endpoint | Case | Result |
|---|---|---|
| `GET /health` | — | ✅ 200 `{status: ok}` |
| `GET /customers/` | empty + populated | ✅ 200 |
| `POST /customers/` | valid | ✅ 200, row created (UUID returned) |
| `POST /customers/` | duplicate email | ⚠️ 200 — **created 2nd row** (see Finding A) |
| `POST /tickets/` | valid (FK to customer) | ✅ 200, `status: open` |
| `GET /tickets/` | — | ✅ 200 |
| `POST /api/webform` | missing CSRF | ✅ 403 `csrf_token_invalid` |
| `POST /api/webform` | bad category | ✅ 422 (clear allowed-values msg) |
| `POST /api/webform` | valid CSRF | ✅ reached rate-limit + reCAPTCHA stage |

**Redis validated end-to-end**: after webform calls, Redis held
`webform:rate:ip:127.0.0.1` and `webform:rate:customer:<email>`; the IP counter
incremented `2 → 4` across requests with a ~1h TTL (matches the 3600s window).
This proves `RedisRateLimiter.hit()` runs against the Helm Redis.

---

## 5. Unit Test Results (host: Python 3.14.3, pytest 9.0.2)

Run **per service** (authoritative):

| Suite | Result |
|---|---|
| `services/_shared/tests` | 86 passed |
| `services/kafka-consumer/tests` | 14 passed |
| `services/gmail-integration/tests` | 82 passed, 1 skipped |
| `services/whatsapp-integration/tests` | 79 passed, 1 skipped |
| `services/dlq-handler/tests` | 9 passed |
| **Total** | **270 passed, 2 skipped, 0 real failures** |

**Harness notes (not product bugs):**
- Running `pytest services` (all at once, default import mode) errors on **duplicate
  test basenames** across services (`test_dedup.py`, `test_outbound.py`, …).
  `--import-mode=importlib` resolves collection.
- Under one combined process, 5 whatsapp `test_dedup.py` cases fail with an asyncio
  **event-loop-teardown `RuntimeError`** (a loop closed by an earlier suite). The same
  file passes **9/9 in isolation** → cross-suite loop bleed, not a logic defect.
- No dedicated `services/api` unit suite exists. The webform Redis limiter has **no unit
  test** — it was validated live (above). `tests/e2e/test_webform_e2e.py` is a `pytest.skip` stub.

**Optional deps missing on host venv** (don't affect the suites above): `redis`, `aiokafka`, `fakeredis`.

---

## 6. New Findings for the Next Batch (Integration Pipeline)

**Finding A — basic CRUD doesn't match the PII migration.**
Migration `007_customers_pii_encryption` intentionally **dropped `UNIQUE(email)`** and moved
dedup/uniqueness onto `email_fingerprint` (HMAC-SHA256) + `*_enc` ciphertext columns.
But `services/api/crud.create_customer` still does a plaintext `INSERT (name, email, …)` with
**no `email_fingerprint`**. Consequences:
- Duplicate-email dedup (the `409` path) **silently never fires**.
- PII is written in **plaintext** by this path.

These "basic CRUD" routers are Phase-2 scaffolding; the real ingest path is
webform → Kafka → consumer. Decide whether to (a) retire/guard the demo CRUD write path,
or (b) make it encryption-aware. **Not fixed in this batch** (scope decision).

**Finding B — Kafka not reachable from the cluster (local).**
API pod has `KAFKA_BOOTSTRAP_SERVERS=localhost:9092`. The `crm-kafka-*` brokers run as
plain Docker containers **outside** the kind network, so the full webform `202 → Kafka publish`
path can't complete locally. The Redis-dependent stages (CSRF, IP + customer rate limiting)
**are** fully validated. Kafka belongs to the integration-pipeline batch.

---

## 7. What Is Now Validated ✅

- Redis deployed and reachable in-cluster; rate limiter works against it (counter + TTL).
- API correctly reads `DATABASE_URL` and talks to in-cluster Postgres.
- Customers + tickets CRUD (create/list, FK integrity, validation, error taxonomy).
- Webform CSRF (403), input validation (422), and Redis rate limiting.
- 270 service unit tests green (per-service).

## 8. Known Gaps (carry forward) ⚠️

- PII write-path mismatch in demo CRUD (Finding A).
- Kafka unreachable from cluster locally (Finding B) → full async pipeline unproven locally.
- No `services/api` unit suite; webform limiter has no unit test.
- Combined-run pytest needs `--import-mode=importlib` + async-loop isolation.
