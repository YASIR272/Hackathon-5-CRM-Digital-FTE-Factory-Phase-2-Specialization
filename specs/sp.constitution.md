# CRM Digital FTE - Phase 3: Integration Constitution

**Version**: 3.0.0 | **Ratified**: 2026-04-17 | **Last Amended**: 2026-04-17

---

## Preamble

Phase 1 proved the concept (keyword-based, JSON-file prototype). Phase 2 specialized the
architecture around PostgreSQL, Kafka, OpenAI Agents SDK, and Kubernetes manifests — but
channels, consumers, and the web surface were still scaffolded or simulated. Phase 3:
**Integration** is where the system becomes real: live channel integrations (Gmail API,
Twilio WhatsApp Sandbox, Next.js Web Form), real Kafka consumers processing live traffic,
a Kubernetes deployment that can be exercised end-to-end, and a 24-hour multi-channel
chaos test that certifies production readiness.

This constitution extends and inherits from the Phase 2 Constitution (v2.0.0). Every
Phase 2 principle remains in force unless explicitly superseded here. Where Phase 2
said "must be capable of", Phase 3 says "must actually do".

---

## Core Principles

### I. Real Channel Integration (No Simulation)

All three customer channels must be **live** in Phase 3. CLI simulators, fixture-only
mocks, and stubbed webhooks are prohibited in deployed environments.

- **Gmail**: Real Gmail API with OAuth 2.0 + Pub/Sub push notifications; watch() renewed
  automatically before the 7-day expiry; history IDs checkpointed to PostgreSQL.
- **WhatsApp**: Real Twilio WhatsApp Sandbox with signed webhook (X-Twilio-Signature
  validated on every request); sandbox join code documented; outbound messages use
  approved session templates.
- **Web Form**: Next.js 14 production build deployed behind the same ingress, posting to
  the FastAPI `/api/webform` endpoint with CSRF token + rate limiting.

Mocks are permitted **only** in unit tests and CI integration tests. Staging and
production MUST use real credentials.

### II. Production Readiness Over Feature Breadth

Phase 3 freezes feature scope and hardens what exists. New agents, new channels, or new
tools require a MAJOR version bump of this constitution. Time spent in Phase 3 is spent
on: retries, idempotency, circuit breakers, graceful shutdown, migration safety, secret
rotation, backpressure, and runbooks — **not** on new capabilities.

### III. The 24-Hour Multi-Channel Test is the Gate

Phase 3 is not complete until the system passes the **24-Hour Multi-Channel Chaos Test**
(see Testing Standards, §6). This is a non-negotiable, binary gate. A system that works
for 23 hours and 55 minutes does not pass.

### IV. Observability is a Feature, Not a Log Line

Every request, every Kafka message, every agent tool call, every external API call must
be traceable end-to-end via a single `correlation_id`. A support engineer must be able
to answer "what happened to this customer's WhatsApp message at 03:17 UTC?" in under
two minutes using only dashboards and logs — without attaching a debugger.

- Structured JSON logs (timestamp, level, service, correlation_id, customer_id, event).
- Prometheus metrics: RED (Rate, Errors, Duration) for every service + USE (Utilization,
  Saturation, Errors) for every resource.
- OpenTelemetry traces spanning: webhook → Kafka → consumer → agent → DB → response.
- Grafana dashboards per service; alerts on SLO burn rate, not on raw thresholds.

### V. Security by Default

All integration points are adversarial surfaces. Phase 3 assumes the network is hostile.

- Every webhook verifies signatures before deserializing the payload.
- Every secret is mounted from Kubernetes Secrets (or an external secret store); no
  secrets in code, config maps, env files committed to git, or container images.
- Every external API call uses a dedicated service account with least privilege.
- PII is encrypted at rest (AES-256) and redacted in logs (emails, phones, names).
- Rate limits enforced per customer AND per channel AND per IP.
- Dependency scanning (Trivy or equivalent) gates every container build.

### VI. Scalability via Horizontal, Stateless Services

Every service except stateful stores (PostgreSQL, Kafka) must be horizontally scalable
and stateless. Session state, webhook dedup state, and consumer offsets live in
PostgreSQL or Kafka — never in a pod's memory or local disk.

- HorizontalPodAutoscaler on every Deployment with CPU and custom metric triggers.
- Kafka consumer groups with partition counts sized for 3x current peak.
- Database connection pooling (PgBouncer) with connection caps per service.
- Graceful shutdown: SIGTERM → stop accepting work → drain in-flight → commit offsets →
  exit within 30s.

### VII. Event-Driven Integration with Exactly-Once Semantics

Kafka is the backbone of Phase 3. All channel ingestion writes to Kafka before any
business logic runs. Consumers are idempotent and commit offsets only after successful
processing.

- Producers include `message_id` (UUID) and `correlation_id` in every event.
- Consumers use a dedup table (`processed_messages`) keyed on `message_id` with a
  30-day TTL — a replay is safe.
- Dead-letter topics (`*.dlq`) for poison messages; alerts fire when DLQ depth > 0.
- At-least-once delivery + idempotent consumers = effective exactly-once.

---

## Technology Decisions

### Approved Technologies (Phase 3 Additions & Confirmations)

| Layer | Technology | Version | Status | Justification |
|-------|-----------|---------|--------|---------------|
| Agent Framework | OpenAI Agents SDK | Latest | **Promoted to prod** | Structured tools, function calling, traceability |
| Email Integration | Gmail API + Cloud Pub/Sub | v1 | **New (live)** | Push delivery, OAuth 2.0, quota headroom for 24h test |
| WhatsApp Integration | Twilio WhatsApp Sandbox | 2010-04-01 | **New (live)** | Official API, webhook-based, signature verification |
| Web Frontend | Next.js 14 (App Router) + React 18 | 14.2+ | **Promoted to prod** | SSR, Edge runtime, TypeScript, Tailwind |
| Event Streaming | Apache Kafka | 3.5+ | Confirmed | Real consumers in Phase 3 (Phase 2 was scaffolding) |
| Backend API | FastAPI | 0.104+ | Confirmed | Async, OpenAPI, Pydantic v2 |
| Database | PostgreSQL | 15+ | Confirmed | Source of truth, ACID |
| Orchestration | Kubernetes | 1.28+ | **Promoted to prod** | Live deployment of all services |
| Ingress | NGINX Ingress Controller | 1.10+ | **New** | TLS termination, rate limits, routing |
| Secrets | Kubernetes Secrets + External Secrets Operator | Latest | **New** | Rotation without restart |
| Observability | Prometheus + Grafana + Loki + Tempo | Latest | **Expanded** | Metrics + logs + traces, unified |
| CI/CD | GitHub Actions | Latest | **New** | Build, test, scan, deploy |
| Container Registry | GitHub Container Registry (GHCR) | Latest | **New** | Signed images, SBOMs |

### Prohibited in Phase 3

- **CLI simulators** in staging or production (unit tests only).
- **Polling** Gmail/Twilio instead of webhooks/Pub/Sub.
- **In-memory** consumer offset tracking or dedup state.
- **Synchronous** calls between services where a Kafka event would suffice.
- **Unsigned** container images in the cluster.
- **Shared** OAuth/API credentials across services (each service gets its own).
- **New agents or new channels** without a constitution amendment.

### Technology Rationale (Architecturally Significant)

**Why Twilio WhatsApp Sandbox over WhatsApp Cloud API?** Sandbox has zero onboarding
friction for the 24-hour test; Cloud API requires business verification that blocks the
hackathon timeline. A migration ADR is expected in Phase 4.

**Why Gmail API + Pub/Sub over IMAP?** Push delivery, no polling cost, OAuth 2.0
natively, and Google's 7-day watch renewal is a known pattern. IMAP IDLE has connection
stability issues under Kubernetes pod churn.

**Why Next.js 14 App Router?** Server components reduce client JS, built-in API routes
eliminate a BFF tier, and Vercel/self-hosted parity means the same build runs in k8s.

**Why promote Kubernetes (not Docker Compose) for Phase 3?** The 24-hour test requires
HPA, rolling restarts, liveness/readiness probes, and pod anti-affinity — all first-
class in k8s, absent in Compose.

---

## Folder Structure

Phase 3 **extends** the Phase 2 structure. No top-level directories are removed.
Additions are marked **[NEW]** and changes **[CHANGED]**.

```
Phase-3-Integration/
├── specs/                              # Feature specs & constitution
│   ├── sp.constitution.md              # [CHANGED] This file (v3.0.0)
│   └── <feature-name>/
│       ├── spec.md
│       ├── plan.md
│       └── tasks.md
│
├── services/                           # Microservices
│   ├── api/                            # FastAPI backend (hardened)
│   ├── agents/                         # OpenAI Agents SDK (prod wiring)
│   ├── kafka-consumer/                 # [CHANGED] Real consumers, not stubs
│   ├── gmail-integration/              # [CHANGED] Real OAuth + Pub/Sub push
│   │   ├── src/
│   │   │   ├── oauth.py
│   │   │   ├── pubsub_handler.py
│   │   │   ├── watch_renewer.py        # [NEW] Cron job for watch() renewal
│   │   │   └── history_checkpoint.py   # [NEW] historyId persistence
│   │   └── tests/
│   ├── whatsapp-integration/           # [CHANGED] Real Twilio webhook
│   │   ├── src/
│   │   │   ├── webhook.py
│   │   │   ├── signature.py            # [NEW] X-Twilio-Signature verification
│   │   │   └── outbound.py             # [NEW] Approved template sender
│   │   └── tests/
│   └── dlq-handler/                    # [NEW] Dead-letter queue processor
│
├── web/                                # Next.js 14 Web Form (production)
│   ├── src/
│   │   ├── app/
│   │   │   ├── (public)/support/       # [NEW] Customer-facing form
│   │   │   └── api/submit/             # [NEW] Proxy to FastAPI
│   │   ├── components/
│   │   └── lib/
│   ├── public/
│   ├── next.config.mjs
│   └── Dockerfile
│
├── database/                           # PostgreSQL
│   ├── migrations/
│   │   ├── 001_phase2_baseline.sql
│   │   ├── 002_processed_messages.sql  # [NEW] Idempotency/dedup table
│   │   ├── 003_gmail_checkpoints.sql   # [NEW] historyId store
│   │   └── 004_secret_rotation_log.sql # [NEW] Rotation audit
│   ├── schema.sql
│   └── seed_data.sql
│
├── deployments/                        # Kubernetes
│   ├── k8s/
│   │   ├── base/                       # [NEW] Kustomize base
│   │   ├── overlays/
│   │   │   ├── staging/                # [NEW]
│   │   │   └── prod/                   # [NEW]
│   │   ├── ingress/                    # [NEW] NGINX Ingress + TLS
│   │   ├── hpa/                        # [NEW] HorizontalPodAutoscalers
│   │   ├── network-policies/           # [NEW] NetworkPolicy per service
│   │   └── secrets/                    # [NEW] ExternalSecret definitions
│   ├── docker-compose.yml              # Local dev only
│   └── helm/
│
├── observability/                      # [NEW] Entire directory
│   ├── prometheus/
│   │   ├── rules.yaml                  # Alerting rules + SLOs
│   │   └── scrape-configs.yaml
│   ├── grafana/
│   │   ├── dashboards/
│   │   │   ├── api-slo.json
│   │   │   ├── kafka-lag.json
│   │   │   ├── agent-costs.json
│   │   │   └── channel-health.json
│   │   └── provisioning/
│   ├── loki/
│   └── tempo/
│
├── tests/                              # Integration + E2E + load + chaos
│   ├── integration/
│   ├── e2e/
│   │   ├── gmail/                      # [NEW]
│   │   ├── whatsapp/                   # [NEW]
│   │   └── webform/                    # [NEW]
│   ├── load/
│   │   └── k6/                         # [NEW] k6 scripts for load tests
│   └── chaos/                          # [NEW] 24-hour test harness
│       ├── scenarios/
│       ├── injectors/                  # Pod kill, network partition, etc.
│       └── scorecard.py
│
├── .github/                            # [NEW]
│   └── workflows/
│       ├── ci.yml
│       ├── container-build.yml
│       └── deploy-staging.yml
│
├── docs/                               # Documentation
│   ├── architecture.md
│   ├── api.md
│   ├── runbook.md                      # [CHANGED] Expanded for Phase 3
│   ├── oncall-playbook.md              # [NEW]
│   └── chaos-test-report.md            # [NEW] Filled after 24h test
│
└── history/                            # SDD artifacts (unchanged)
    ├── prompts/
    └── adr/
```

**Structural Rules:**

1. **Additive only** — Phase 3 does not delete Phase 2 directories. Deprecations are
   marked in code comments and removed in Phase 4.
2. **Service boundaries are firm** — no cross-service imports. Services share contracts
   via Kafka event schemas and OpenAPI specs, not Python modules.
3. **Every new service** gets: `src/`, `tests/`, `Dockerfile`, `requirements.txt` (or
   `package.json`), a Kubernetes Deployment+Service+HPA in `deployments/k8s/base/`, and
   a Prometheus ServiceMonitor in `observability/prometheus/`.
4. **Migrations are forward-only and reversible** — every `NNN_up.sql` has a
   `NNN_down.sql` tested in CI.

---

## Security & Compliance Rules

### Secrets Management

- **All secrets** (OAuth refresh tokens, Twilio auth tokens, DB passwords, OpenAI API
  keys, JWT signing keys) are stored in Kubernetes Secrets, projected via
  `ExternalSecret` objects from an external store (HashiCorp Vault, AWS Secrets Manager,
  or 1Password Connect — chosen in Phase 3 ADR).
- **No secrets in git** — pre-commit hook + CI scan (gitleaks) enforce this.
- **Rotation**: every secret supports rotation without pod restart (SIGHUP reload or
  short-lived token refresh). Rotation events logged to `secret_rotation_log` table.
- **Scope**: each service has its own secret namespace; no shared credentials.

### Webhook & Integration Security

- **Twilio**: `X-Twilio-Signature` verified on every inbound webhook using the
  service's auth token. Requests with invalid signatures return 403 and are logged to a
  security-events topic.
- **Gmail Pub/Sub**: push subscription uses OIDC token verification; only requests
  bearing a valid Google-signed JWT from our service account are processed.
- **Web Form**: CSRF token (double-submit cookie), rate limit (20 submissions / IP / hr,
  100 / customer / hr), reCAPTCHA v3 score > 0.5, and server-side input sanitization.

### PII & Data Protection

- **Encryption at rest**: customer names, emails, and phone numbers stored in `BYTEA`
  columns encrypted with pgcrypto (key from KMS).
- **Encryption in transit**: TLS 1.2+ on every external ingress; mTLS between services
  in-cluster (via service mesh or cert-manager-issued certs).
- **Log redaction**: structured logger redacts fields named `email`, `phone`, `name`,
  `ssn`, `credit_card` before emission. Redaction is a library, not per-call discipline.
- **Retention**: interaction rows retained 90 days, then archived to cold storage;
  customer data deleted within 30 days of a verified deletion request.
- **Audit log**: every PII read logs `(timestamp, actor, customer_id, purpose,
  correlation_id)` to an append-only `pii_access_log` table.

### Network Security

- **NetworkPolicy** on every namespace: default-deny, then allow-list per service.
- **Ingress**: only the NGINX ingress controller and the Next.js web form are
  internet-reachable. All backend services are cluster-internal only.
- **Egress**: restricted to known external domains (Gmail, Twilio, OpenAI). Egress via
  a proxy with allowlist enforcement.

### Compliance Posture

Phase 3 is not a certified environment, but targets GDPR-aligned behaviors:
data minimization, right-to-erasure, audit logs, and breach-notification-ready logging.
A formal compliance audit is scheduled for Phase 4.

---

## Testing Standards

Phase 3 testing is more stringent than Phase 2. The pyramid is the same; the gates are higher.

### 1. Unit Tests

- **Coverage target**: 85% line coverage per service (up from 80% in Phase 2).
- **Location**: `services/<name>/tests/unit/`.
- **Requirements**:
  - Every pure function with business logic has a unit test.
  - External calls (Gmail, Twilio, OpenAI, Kafka, DB) are mocked with contract-verified
    fakes (e.g., `moto`, `responses`, `confluent_kafka.Mock`).
  - Tests run in < 60s per service in CI.
- **Run frequency**: every commit (pre-push hook + CI).

### 2. Integration Tests

- **Location**: `tests/integration/` and `services/<name>/tests/integration/`.
- **Requirements**:
  - Every Kafka topic has a producer+consumer round-trip test.
  - Every API endpoint has a contract test against a real (Testcontainers) PostgreSQL
    + Kafka.
  - Every migration has an up/down test.
- **Run frequency**: every PR.

### 3. End-to-End (E2E) Tests

- **Location**: `tests/e2e/`.
- **Requirements**:
  - **Gmail E2E**: send a real email to a test mailbox → assert ticket created,
    response sent within 30s, customer memory updated.
  - **WhatsApp E2E**: send a message via Twilio sandbox → assert same.
  - **WebForm E2E**: submit form via Playwright → assert same.
  - **Cross-channel E2E**: same customer contacts via email + WhatsApp + web form; all
    three interactions appear in unified memory.
- **Run frequency**: nightly against staging; every PR against ephemeral env.

### 4. Load Tests

- **Tool**: k6 (scripts in `tests/load/k6/`).
- **Scenarios**:
  - **Sustained**: 1000 msg/min for 30 minutes across 3 channels (33% each).
  - **Spike**: 0 → 3000 msg/min in 10s, hold 2 minutes.
  - **Soak**: 500 msg/min for 4 hours.
- **Success criteria**:
  - Zero message loss (producer ACKs = consumer commits).
  - p95 end-to-end latency < 3s under sustained load.
  - p99 < 8s under spike.
  - HPA scales within 2 minutes of load increase.
  - No memory leaks (RSS stable after warmup).
- **Run frequency**: weekly + before the 24-hour test.

### 5. Chaos Tests (Pre-24h)

- **Tool**: custom harness in `tests/chaos/` (uses `chaos-mesh` or `litmus`).
- **Scenarios**:
  - Kill a random API pod every 5 minutes.
  - Partition Kafka from one consumer for 60s.
  - Inject 500ms latency on OpenAI API.
  - Expire Gmail OAuth token mid-stream.
  - Twilio returns 429 for 2 minutes.
- **Success criteria**: zero customer-visible errors; all DLQs drain within SLO.
- **Run frequency**: before the 24-hour test, and weekly in staging.

### 6. The 24-Hour Multi-Channel Chaos Test (Phase 3 Gate)

This is the **single binary gate** for Phase 3 completion.

**Setup:**
- Full production-replica k8s cluster (staging).
- All 3 channels live: Gmail (real inbox), Twilio WhatsApp Sandbox, Next.js form.
- Synthetic customer generator producing realistic traffic mix:
  - 40% email, 35% WhatsApp, 25% web form
  - Baseline: 100 msg/min; random spikes to 500 msg/min every 2 hours
  - 20% of customers use multiple channels (to stress cross-channel memory)

**During the 24 hours:**
- Chaos injectors run continuously (pod kills, network delays, API throttling).
- One planned rolling restart of every service at hour 12.
- One secret rotation at hour 18.

**Pass criteria (ALL must hold):**

| Metric | Target |
|--------|--------|
| Uptime | ≥ 99.9% (≤ 86s total downtime) |
| Message loss | Zero |
| p95 end-to-end latency | < 2s |
| p99 end-to-end latency | < 5s |
| Error rate | < 1% |
| Escalation rate | 15–40% (healthy band) |
| Cross-channel memory accuracy | 100% (sampled audit of 200 customers) |
| DLQ depth at end | 0 (all poison messages resolved) |
| Agent cost variance | Within ±15% of forecast |
| Zero P0/P1 incidents | Required |
| Alert fatigue | < 5 false-positive alerts total |

**Scorecard** is produced by `tests/chaos/scorecard.py` and committed to
`docs/chaos-test-report.md`. A failed 24-hour test requires root-cause analysis, a
fix, and a **fresh 24-hour run** — partial credit is not accepted.

### Test Data & Hygiene

- Synthetic PII only (Faker-generated, deterministically seeded per test).
- Tests clean up after themselves (tear-down deletes ticket, customer, Kafka topic).
- Tests never run against production DB, Kafka, or Twilio/Gmail/OpenAI prod credentials.
- Each test run gets a unique `correlation_id` prefix for traceability.

---

## Deployment & Release Standards

### Environments

| Environment | Purpose | Data | Secrets | Auto-Deploy |
|-------------|---------|------|---------|-------------|
| **local** | Developer laptop | Docker Compose, synthetic | `.env.local` (gitignored) | N/A |
| **ci** | Ephemeral per-PR | Testcontainers | GitHub Secrets (short-lived) | On PR open |
| **staging** | Pre-prod, 24h test target | Synthetic + anonymized | ExternalSecret from Vault | On merge to `main` |
| **prod** | Live customers (Phase 4) | Real | ExternalSecret from Vault | Manual approval |

### Release Gates (Staging → Prod)

Prod deploys (in Phase 4, previewed now) require:
1. Green CI on `main`.
2. Staging has been running current image for ≥ 24 hours without P0/P1.
3. 24-hour test scorecard on file and passing.
4. Manual approval from two team members.
5. Runbook entry for any known limitations.

### Rollback

- **Image rollback**: `kubectl rollout undo` within 2 minutes.
- **Schema rollback**: every migration has a tested `down.sql`; rollback window is 1
  release (migrations are backward-compatible across one version).
- **Kafka schema rollback**: event schemas are additive for 90 days; consumers tolerate
  unknown fields.

---

## Amendment Process

### When to Amend

This constitution must be amended when:
- A new channel, agent, or major technology is adopted.
- A core principle is weakened, strengthened, or retired.
- Security or compliance requirements change (new regulation, new audit finding).
- The 24-hour test criteria change.

### Procedure

1. **Propose**: open an ADR in `history/adr/NNN-title.md` describing the change,
   rationale, alternatives considered, and blast radius.
2. **Review**: minimum 2 team approvals on the ADR PR. Security/compliance changes
   require a security reviewer.
3. **Amend**: update `specs/sp.constitution.md` with a version bump:
   - **MAJOR**: removing or materially weakening a principle, changing the 24-h gate.
   - **MINOR**: adding a principle, tightening standards, adding tech to the approved list.
   - **PATCH**: clarifications, typos, non-semantic refinements.
4. **Propagate**: update dependent templates (`plan-template.md`, `tasks-template.md`,
   `spec-template.md`), runbooks, and CI checks.
5. **Announce**: append to Version History below; notify team in the standup following
   the merge; effective date is the merge date unless otherwise specified.
6. **Sync Impact Report**: prepend as an HTML comment at the top of this file listing:
   old→new version, modified/added/removed principles, dependent files updated.

### Version History

- **Version 3.0.0** (2026-04-17): **Phase 3 Integration constitution.** Real Gmail API,
  Twilio WhatsApp Sandbox, Next.js web form, real Kafka consumers, Kubernetes
  deployment, 24-hour multi-channel chaos test as completion gate. Adds observability,
  chaos testing, CI/CD, secret rotation, NetworkPolicy, and idempotency standards.
  Supersedes v2.0.0.
- **Version 2.0.0** (2026-04-02): Phase 2 Specialization constitution (PostgreSQL,
  Kafka scaffolding, OpenAI Agents SDK, Kubernetes manifests). SUPERSEDED.
- **Version 1.0.0** (2026-03-27): Phase 1 Incubation constitution (keyword matching,
  JSON files). SUPERSEDED.

---

This constitution governs all work during **Phase 3: Integration**. It is the binding
reference for every spec, plan, task, ADR, and PR authored during this phase.
