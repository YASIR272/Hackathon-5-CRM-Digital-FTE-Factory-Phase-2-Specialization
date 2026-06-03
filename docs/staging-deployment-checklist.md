# Staging Deployment Checklist (Real Environment — EKS)

**Created**: 2026-06-02
**Owner**: Technical Lead
**Precondition**: Local batch complete (Redis + API↔DB validated — see
`docs/local-redis-batch-checkpoint-2026-06-02.md`).
**Approach**: Hybrid (Option 3) — local proven, now promote to a real staging cluster.

> This is the **T002-onwards** checklist: moving from `kind` to a managed cluster (AWS EKS
> or equivalent) and standing up the dependencies that local couldn't exercise (real Kafka,
> real reCAPTCHA, encrypted PII, observability).

---

## 0. Pre-Flight (before touching the cluster)

- [ ] Confirm cloud account + region, VPC/subnets, and IAM roles for the team.
- [ ] Decide cluster sizing (node count/type) against the NFR budgets in the constitution.
- [ ] Pick a container registry (ECR) and confirm push/pull credentials.
- [ ] Confirm DNS + TLS strategy (ingress hostname, ACM cert / cert-manager).
- [ ] Inventory all secrets needed (DB, Redis, OpenAI, reCAPTCHA, Gmail OAuth, Twilio,
      `PII_MASTER_KEY`, `PII_FP_KEY`) and where they live (External Secrets Operator / SSM / Secrets Manager).

## 1. Cluster & Namespace

- [ ] EKS cluster reachable; `kubectl config current-context` points at staging.
- [ ] `crm-staging` namespace created.
- [ ] Storage class for **persistent** Postgres + Redis (NOT `EmptyDir` — local used ephemeral).
- [ ] Ingress controller installed (ingress-nginx or ALB).
- [ ] Resource requests/limits reviewed (local used 100m/512Mi for API — re-baseline for staging load).

## 2. Datastores (real, persistent)

- [ ] **PostgreSQL**: managed RDS *or* Helm with persistence **enabled** + backups.
- [ ] **Redis**: managed ElastiCache *or* `bitnami/redis` with **auth ENABLED** + persistence.
      - ⚠️ Local ran auth-disabled; staging MUST enable auth and move `REDIS_URL` into a Secret.
- [ ] DB migrations applied **in order** (`001` … `007`) via the migration job — not `schema.sql`.
- [ ] Verify `customers` has `email_enc`/`email_fingerprint` + `uq_customers_email_fingerprint`.

## 3. Application Config & Secrets

- [ ] `DATABASE_URL` points at the staging DB (the API now honors it — fix shipped this batch).
- [ ] `REDIS_URL` points at staging Redis **with auth** (from Secret, not ConfigMap).
- [ ] `KAFKA_BOOTSTRAP_SERVERS` points at the **real in-cluster Kafka** (Finding B from local —
      brokers must be reachable from pods, unlike the local Docker-only brokers).
- [ ] `RECAPTCHA_SECRET_KEY` = **real** key (local used a dummy → verifier rejected all).
- [ ] `PII_MASTER_KEY` + `PII_FP_KEY` present so encryption/fingerprint backfill can run.
- [ ] `OTEL_SDK_DISABLED` **unset/false** in staging (local disabled it).

## 4. Build & Image Supply Chain

- [ ] CI builds `api` (+ all services) and pushes to ECR with an **immutable tag** (git SHA),
      not `:local` / `:latest`.
- [ ] `imagePullPolicy: Always` (or pinned digest) in staging manifests.
- [ ] kustomize overlay for `staging` (separate from `local-testing`).

## 5. Integration Paths to Prove (couldn't be done locally)

- [ ] **Full webform → Kafka → consumer → ticket** (Finding B blocked this locally).
- [ ] **PII encryption**: run `services/api/jobs/pii_backfill.py`; confirm plaintext zeroed,
      `email_fingerprint` populated, dedup via fingerprint works.
- [ ] **Resolve Finding A**: decide demo-CRUD write path — retire/guard it, or make it
      encryption-aware so it writes `email_fingerprint` + `*_enc` and dedup `409` fires.
- [ ] Gmail + WhatsApp inbound/outbound against real (or sandbox) credentials.
- [ ] DLQ handler + replayer against real Kafka.

## 6. Observability & Ops

- [ ] OTel traces/metrics/logs flowing to the staging backend; `/health` + readiness wired.
- [ ] Dashboards + alert thresholds per the runbook (`docs/runbook.md`, `docs/oncall-playbook.md`).
- [ ] HPA / network policies / ingress manifests applied (`deployments/k8s/...`).

## 7. Test & Validation Gate

- [ ] Per-service unit suites green in CI (use `--import-mode=importlib`; isolate async loops
      so the whatsapp `test_dedup` cross-suite bleed doesn't recur — see local checkpoint §5).
- [ ] Implement the `tests/e2e/test_webform_e2e.py` stub (currently `pytest.skip`).
- [ ] Real-account E2E (T-series) green.
- [ ] Chaos / 24h gate prep (`docs/24h-preflight-checklist.md`).

## 8. Rollback

- [ ] Documented rollback: previous image tag + `migrations/*.down.sql` order verified.
- [ ] DB backup taken before first migration run.

---

### Carry-forward fixes from the local batch
1. **API `DATABASE_URL` support** — shipped (`config.py` + `database.py`). Verify in staging.
2. **`REDIS_URL` is ConfigMap-canonical** locally → in staging move to a **Secret with auth**.
3. **Finding A (PII write-path)** — open decision before real PII flows.
4. **Finding B (Kafka reachability)** — must be solved in-cluster for the async pipeline.
