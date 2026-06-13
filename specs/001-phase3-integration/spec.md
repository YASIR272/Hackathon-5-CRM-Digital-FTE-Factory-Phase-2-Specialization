# Feature Specification: Phase 3 — Integration (Live Channels & 24-Hour Production Gate)

**Feature Branch**: `001-phase3-integration`
**Created**: 2026-04-17
**Status**: Draft
**Input**: "Create the overall Phase 3 specification covering real channel integrations
(Gmail, Twilio WhatsApp, Next.js Web Form), real Kafka consumers, Kubernetes deployment,
and a 24-hour multi-channel chaos test as the completion gate."

---

## Executive Summary

Phase 3 — **Integration** — takes the hardened, production-grade architecture delivered
in Phase 2 (PostgreSQL source-of-truth, event-driven backbone, OpenAI Agents SDK,
Kubernetes manifests) and connects it to the real world. Where Phase 2 proved the
system *could* handle real traffic, Phase 3 proves that it *does*.

The phase centers on four converging streams of work:

1. **Live channel integration** — Gmail API (OAuth 2.0 + push notifications), Twilio
   WhatsApp Sandbox, and a customer-facing Next.js 14 web form — replacing every CLI
   simulator and stubbed webhook inherited from Phase 2.
2. **Real event processing** — Kafka consumers that have been scaffolded in Phase 2 are
   promoted to fully-implemented, idempotent, DLQ-enabled processors running under
   Kubernetes with auto-scaling.
3. **Deployable production topology** — every service runs in a Kubernetes cluster
   behind an ingress controller, with secrets sourced from an external secret store,
   network policies enforced, and full observability (metrics, logs, traces) wired in.
4. **The 24-Hour Multi-Channel Chaos Test** — a single, binary completion gate: the
   live system must process realistic synthetic traffic across all three channels for
   a continuous 24-hour window, while chaos injectors disrupt pods, networks, and
   external APIs, without losing a message, breaching latency SLOs, or requiring
   human intervention.

Phase 3 is intentionally **scope-frozen**: no new agents, no new channels, no new
business capabilities. The entire engineering budget is spent on integration,
hardening, observability, and validation. When Phase 3 exits, the product is ready
for a controlled production onboarding in Phase 4.

---

## User Scenarios & Testing *(mandatory)*

### User Story 1 — Live Email Ticketing via Gmail (Priority: P1)

A customer sends a support email from their personal Gmail to the organization's
published support address. Within seconds, the system ingests the email via push
notification, classifies it, generates a grounded response, and sends a reply back
through the same Gmail thread. The conversation is visible in the unified customer
record and is durable across service restarts.

**Why this priority**: Email is the highest-volume channel in most support
organizations and the one most customers default to. Without live Gmail, there is no
Phase 3 — it is the anchor deliverable.

**Independent Test**: Send a real email to the staging support address from an
external Gmail account; within 30 seconds, verify a reply arrives, a ticket row
exists in the database, and the interaction is counted in the customer's memory.
No other channels need to be working to verify this story.

**Acceptance Scenarios**:

1. **Given** a customer with no prior history, **When** they email the support
   address with a billing question, **Then** a ticket is created, a response
   citing a knowledge-base article is sent to the same thread within 30 seconds,
   and the customer record is populated with an interaction entry.
2. **Given** the system has been running for more than 7 days, **When** the
   underlying mailbox subscription approaches expiry, **Then** the subscription is
   renewed automatically with no missed messages and no operator action required.
3. **Given** a duplicate push notification for an already-processed email,
   **When** the system receives the duplicate, **Then** no second ticket is
   created and no second reply is sent.

---

### User Story 2 — Live WhatsApp Ticketing (Priority: P1)

A customer initiates a conversation via WhatsApp (using the organization's sandbox
opt-in number). Inbound messages are signature-verified, classified, and answered
through an approved session template. Outbound replies respect the 24-hour WhatsApp
session window.

**Why this priority**: WhatsApp is the fastest-growing channel and the primary
demonstration of multi-channel capability. A 24-hour multi-channel test cannot run
without it.

**Independent Test**: From a personal WhatsApp-enabled phone, join the sandbox,
send a test message, and verify a reply arrives within 30 seconds and the
interaction is persisted.

**Acceptance Scenarios**:

1. **Given** a customer who has joined the WhatsApp sandbox, **When** they send a
   product question, **Then** the system verifies the webhook signature, creates
   a ticket, and sends a response within the active 24-hour session window.
2. **Given** a webhook arrives with an invalid or missing signature, **When** the
   system receives it, **Then** the request is rejected with a 403, no ticket is
   created, and the event is recorded in the security audit log.
3. **Given** the same customer has previously emailed support, **When** they now
   message via WhatsApp, **Then** the agent has access to the prior email history
   in its context and greets them as a returning customer.

---

### User Story 3 — Live Web Form Submission (Priority: P1)

A customer visits the public support page, fills in a web form (name, contact
channel, message, optional ticket category), and submits. The submission is
rate-limited, CSRF-protected, sanitized, and routed through the same event pipeline
as the other two channels, producing an identical customer experience.

**Why this priority**: The web form is the catch-all channel for customers who
prefer not to use email or WhatsApp, and it is the simplest to exercise for load
and chaos testing because it has no external API dependency for inbound traffic.

**Independent Test**: Load the staging web form in a browser, submit a test
message, and verify the confirmation page, the ticket row, and the outbound
response (sent via the customer's selected follow-up channel).

**Acceptance Scenarios**:

1. **Given** a customer on the public support page, **When** they submit a valid
   form with a reachable email address, **Then** they see a confirmation page
   with a ticket reference and receive a follow-up email response within 2 minutes.
2. **Given** an attacker attempts to submit the form 50 times in a minute from
   one IP address, **When** they exceed the rate limit, **Then** subsequent
   submissions are rejected with a clear message, and no tickets are created.
3. **Given** the form is submitted with a missing required field, **When** the
   server validates the request, **Then** the customer sees a specific, helpful
   error message and no partial ticket is persisted.

---

### User Story 4 — Unified Cross-Channel Customer Memory (Priority: P1)

A single customer contacts support via email on Monday, WhatsApp on Tuesday, and
the web form on Wednesday. Regardless of channel, the agent handling each
interaction sees the full, unified history of prior interactions, recognizes the
returning customer, and maintains a consistent tone and context.

**Why this priority**: Cross-channel memory is the defining product differentiator
and the most complex correctness property to validate. It is an explicit pass
criterion of the 24-hour test.

**Independent Test**: Using three different channels with the same verified
contact details (email + phone), generate three interactions and assert that all
three appear in the customer's unified memory with correct ordering and
channel attribution.

**Acceptance Scenarios**:

1. **Given** a customer with interactions on all three channels, **When** the
   agent processes their next message on any channel, **Then** the agent's
   context includes a summary of prior interactions across all channels, with
   correct timestamps and channel labels.
2. **Given** two customers whose contact details partially overlap (e.g., shared
   household phone), **When** messages from both arrive, **Then** interactions
   are attributed to the correct distinct customer records based on deterministic
   identity resolution rules.

---

### User Story 5 — The 24-Hour Multi-Channel Production Gate (Priority: P1)

The operations team runs the 24-hour chaos test. A synthetic traffic generator
produces a realistic channel mix for 24 continuous hours. Chaos injectors kill
pods, throttle external APIs, and partition networks. Throughout the run, no
messages are lost, no customer receives a broken reply, and all alerts remain
actionable. At the end, an automated scorecard confirms the gate is passed.

**Why this priority**: This is the single binary gate that determines Phase 3
completion. Every other story is a prerequisite for this one.

**Independent Test**: Run the full chaos harness against staging with real
channel credentials and a synthetic customer generator, collect the scorecard,
and verify every pass criterion from Success Criteria §SC-010 through §SC-020
holds true.

**Acceptance Scenarios**:

1. **Given** a fully deployed staging environment with real channel credentials,
   **When** the 24-hour harness runs from T+0 to T+24h, **Then** the automated
   scorecard shows all pass criteria green and is committed to the chaos test
   report.
2. **Given** a pod is killed at an arbitrary point during the run, **When** the
   pod restarts, **Then** no customer-visible errors occur, no messages are lost,
   and the recovery is visible as a brief uptick on dashboards but does not
   breach SLOs.
3. **Given** an external API begins returning 429 errors for two minutes, **When**
   retries and circuit breakers engage, **Then** the affected channel degrades
   gracefully, the DLQ drains once the API recovers, and no customer receives a
   duplicate or corrupted response.

---

### User Story 6 — Operational Visibility (Priority: P2)

A support engineer receives a customer complaint ("I sent a WhatsApp message at
03:17 UTC and never got a reply"). Using only dashboards and logs, the engineer
identifies the correlation ID, follows the end-to-end trace from webhook to
response, and diagnoses the issue within two minutes.

**Why this priority**: Observability is a required capability under the
constitution, but a troubleshooting workflow is validated against a real
(or simulated) customer report rather than measured at the 24-hour gate level.

**Independent Test**: Seed a specific correlation ID into a test message, and
time an engineer (or a scripted query) tracing that ID end-to-end.

**Acceptance Scenarios**:

1. **Given** a correlation ID from a customer interaction, **When** an engineer
   queries the observability stack, **Then** they see the complete span tree
   (webhook → queue → consumer → agent tool calls → DB writes → outbound send)
   in under two minutes.
2. **Given** an alert fires for elevated error rate on the WhatsApp channel,
   **When** the on-call engineer opens the linked runbook, **Then** the runbook
   provides a specific diagnostic path and a safe mitigation (e.g., pause the
   consumer, drain DLQ).

---

### Edge Cases

- **Duplicate push notifications**: Gmail or WhatsApp may redeliver the same
  event; the system must treat duplicates as idempotent no-ops without creating
  duplicate tickets or duplicate outbound messages.
- **Webhook signature failure**: Invalid signatures must be rejected, logged as
  security events, and rate-limited per source IP to prevent abuse.
- **External API outage mid-conversation**: If the agent LLM or a channel API is
  unreachable, the system must queue, retry with backoff, and eventually
  acknowledge to the customer — never silently drop.
- **Subscription / token expiry**: Long-running channel subscriptions (Gmail
  watch, OAuth tokens) must refresh automatically; a missed refresh must page an
  operator before customer impact.
- **Customer identity ambiguity**: When two possible customer records match
  inbound contact details, the system must use a deterministic resolution rule
  (e.g., most recent verified contact wins) and log the decision.
- **Dead-letter queue depth**: If the DLQ accumulates messages, an alert must
  fire, and a dedicated handler must be available to replay or redact.
- **Simultaneous cross-channel burst**: Same customer contacts all three
  channels within a 10-second window; the system must merge interactions into a
  single coherent conversation thread without race conditions.
- **Deployment during traffic**: Rolling restarts during the 24-hour test must
  not drop in-flight messages or corrupt consumer offsets.
- **Secret rotation**: Mid-test rotation of OAuth tokens and API keys must not
  cause any customer-visible disruption.
- **Clock skew**: Services in different pods must tolerate NTP drift without
  producing out-of-order interactions.

---

## Requirements *(mandatory)*

### Functional Requirements

**Channel Integration**

- **FR-001**: System MUST ingest inbound emails from a designated Gmail mailbox
  via push notifications (not polling) within 10 seconds of delivery.
- **FR-002**: System MUST renew email-channel subscriptions automatically before
  expiry, without operator intervention and without losing messages.
- **FR-003**: System MUST ingest inbound WhatsApp messages via webhook, verifying
  cryptographic signatures before processing.
- **FR-004**: System MUST reject WhatsApp webhooks with invalid signatures and
  log them to a security audit trail.
- **FR-005**: System MUST provide a public web form that accepts customer
  submissions with CSRF protection, input validation, and rate limiting.
- **FR-006**: System MUST send outbound email replies through the same thread
  and address as the inbound message, preserving conversation continuity.
- **FR-007**: System MUST send outbound WhatsApp replies within the active 24-hour
  session window using approved message templates.

**Event Processing**

- **FR-008**: System MUST publish every ingested message to a durable event log
  before any business logic runs.
- **FR-009**: System MUST process every event through an idempotent consumer
  such that replays produce no duplicate side effects.
- **FR-010**: System MUST route poison messages (events that fail processing
  after N retries) to a dead-letter queue and alert operators.
- **FR-011**: System MUST record `correlation_id` and `message_id` on every
  event, propagated end-to-end from webhook to response.

**Customer Data & Memory**

- **FR-012**: System MUST deduplicate customer records across channels using
  deterministic identity rules based on email and phone.
- **FR-013**: System MUST persist every interaction (inbound and outbound) with
  channel, timestamp, classification, and sentiment.
- **FR-014**: System MUST surface a unified customer history to the agent on
  every interaction, including interactions from other channels.
- **FR-015**: System MUST honor a customer deletion request within 30 days,
  removing all identifiable data from active stores.

**Deployment & Operations**

- **FR-016**: System MUST be deployable to a Kubernetes cluster using versioned,
  reviewable manifests (no imperative `kubectl` commands in runbooks).
- **FR-017**: Every service MUST expose liveness, readiness, and startup health
  probes.
- **FR-018**: Every service MUST scale horizontally under load via auto-scaling
  configured on CPU and custom metrics.
- **FR-019**: Every service MUST support graceful shutdown within 30 seconds of
  receiving a termination signal, draining in-flight work and committing state
  before exit.
- **FR-020**: Secrets MUST be sourced from an external secret store; no secret
  material may be committed to source control or baked into container images.

**Observability**

- **FR-021**: Every service MUST emit structured logs containing timestamp,
  level, service name, correlation ID, and redacted payload.
- **FR-022**: Every service MUST expose request-rate, error-rate, and latency
  metrics at p50, p95, and p99.
- **FR-023**: Every cross-service request MUST carry a distributed trace span
  linked to its parent, forming an end-to-end tree per customer interaction.
- **FR-024**: System MUST alert on error budget burn and DLQ depth growth, not
  on raw thresholds.

**Security**

- **FR-025**: All inbound webhooks MUST verify cryptographic signatures before
  processing.
- **FR-026**: All personally identifiable information (names, emails, phone
  numbers) MUST be encrypted at rest.
- **FR-027**: All personally identifiable information MUST be redacted from logs.
- **FR-028**: All inter-service traffic within the cluster MUST use mutual TLS
  or an equivalent authenticated channel.

**Validation**

- **FR-029**: System MUST ship with an automated 24-hour chaos test harness
  capable of exercising all three channels concurrently with chaos injection.
- **FR-030**: System MUST produce a machine-readable scorecard at the end of
  the 24-hour test documenting pass/fail against every defined success criterion.

### Key Entities

- **Customer**: An identifiable person interacting with support; uniquely keyed
  across channels by verified email and/or phone; has an encrypted profile and
  a unified interaction history.
- **Channel**: A specific inbound/outbound medium (email, WhatsApp, web form);
  each with its own authentication, signature scheme, delivery semantics, and
  rate limits.
- **Ticket**: A stateful record of a customer issue; spans one or more
  interactions, has an owning team and a status lifecycle.
- **Interaction**: A single inbound or outbound message; includes channel,
  direction, classification, sentiment, and cost attribution.
- **Event**: An immutable record on the durable log capturing a channel ingress,
  a classification, an outbound send, or a state transition; carries a
  correlation ID.
- **Customer Memory**: A derived, per-customer summary used to ground agent
  responses; updated atomically after each interaction.
- **Dead Letter**: An event that could not be processed after exhausting
  retries; queued for human review or automated replay.
- **Scorecard**: The machine-readable output of the 24-hour test; records
  pass/fail per success criterion and is the gating artifact for Phase 3
  completion.

---

## Success Criteria *(mandatory)*

### Measurable Outcomes

**Channel Liveness**

- **SC-001**: 100% of production-path inbound traffic across all three channels
  is processed through live, external integrations — zero reliance on CLI
  simulators, stubbed webhooks, or fixture-only mocks in staging or production.
- **SC-002**: An external customer sending an email to the support address
  receives a substantive, grounded response in under 30 seconds, 95% of the time.
- **SC-003**: An external customer sending a WhatsApp message to the sandbox
  number receives a substantive response in under 30 seconds, 95% of the time.
- **SC-004**: A public web form submission produces a confirmation page within
  2 seconds and an outbound follow-up response within 2 minutes, 95% of the time.

**Cross-Channel Continuity**

- **SC-005**: 100% of customers contacting support via more than one channel
  during the test window have all interactions unified under a single customer
  record, verified by automated audit.
- **SC-006**: A returning customer's prior-channel interactions are visible to
  the agent on every subsequent interaction, measured by context-inclusion checks.

**Operational Readiness**

- **SC-007**: A support engineer can trace an arbitrary customer interaction
  end-to-end (ingress to response) using only dashboards and logs in under
  2 minutes.
- **SC-008**: Every deployed service can be independently rolled back within
  2 minutes of a regression being detected.
- **SC-009**: Every externally managed secret can be rotated without service
  restart and without customer-visible disruption.

**The 24-Hour Multi-Channel Chaos Test (Phase 3 Completion Gate)**

All of the following must hold for the Phase 3 gate to be considered passed:

- **SC-010**: **Uptime** — system availability across the 24-hour window is
  ≥ 99.9% (no more than 86 seconds of cumulative unavailability).
- **SC-011**: **Zero message loss** — every message ingested by any channel is
  either delivered to a response or routed to the DLQ for deliberate handling;
  no silent drops.
- **SC-012**: **Latency SLO** — 95th-percentile end-to-end latency (ingress to
  outbound response) stays under 2 seconds; 99th-percentile stays under 5 seconds.
- **SC-013**: **Error rate** — customer-visible error rate stays under 1% over
  the full 24-hour window.
- **SC-014**: **Escalation band** — automated escalation rate falls within the
  healthy 15%–40% band (neither under-escalating nor over-escalating).
- **SC-015**: **Cross-channel memory accuracy** — a sampled audit of at least
  200 multi-channel customers confirms 100% accuracy of unified memory.
- **SC-016**: **DLQ terminal state** — at the end of the 24-hour window, the
  dead-letter queue depth is zero (every poison message has been resolved,
  retried, or explicitly redacted).
- **SC-017**: **Cost variance** — agent operating cost over the window is
  within ±15% of the forecast derived from synthetic traffic volume.
- **SC-018**: **No P0/P1 incidents** — zero production-severity incidents
  (either customer-impacting outages or data-loss events) during the window.
- **SC-019**: **Alert fatigue budget** — fewer than 5 false-positive alerts
  fire across the 24-hour window; every real alert is actionable.
- **SC-020**: **Chaos resilience** — planned chaos events (pod kills, API
  throttling, secret rotation, rolling restart) occur as scheduled and produce
  no customer-visible errors.

**Validation Discipline**

- **SC-021**: Every pass criterion is computed automatically by the scorecard
  harness; manual pass/fail is not accepted for any criterion above.
- **SC-022**: A failed 24-hour run is not patched mid-flight; the remediation
  pattern is: stop the run, diagnose, fix, and begin a **fresh** 24-hour run.

---

## Scope & Out of Scope

### In Scope (Phase 3)

- Real, live integration of three customer channels: Gmail API, Twilio WhatsApp
  Sandbox, Next.js web form.
- Promotion of Phase 2 scaffolded Kafka consumers to production-grade
  implementations (idempotent, DLQ-enabled, scalable).
- Full Kubernetes deployment of every service with ingress, HPA, network
  policies, and external secrets.
- Full observability stack (metrics, logs, traces) with dashboards and
  SLO-driven alerting.
- CI/CD pipeline covering build, test, scan, and staging deploy.
- Automated 24-hour multi-channel chaos test harness with scorecard.
- Runbooks and on-call playbook for the live system.
- Security hardening: signature verification, log redaction, PII encryption at
  rest, mTLS in cluster, rate limiting, dependency scanning.

### Explicitly Out of Scope (Deferred to Phase 4)

- **Production go-live with real paying customers** — Phase 3 validates on
  staging; Phase 4 owns the controlled production ramp.
- **New channels** beyond the three listed (e.g., SMS, voice, in-app chat).
- **New agents** beyond the Phase 2 trio (intent, response, escalation).
- **Migration from Twilio WhatsApp Sandbox to WhatsApp Cloud API** — requires
  business verification and is owned by Phase 4.
- **Formal regulatory certification** (SOC 2, HIPAA, etc.) — Phase 3 targets
  GDPR-aligned behaviors but no formal audit.
- **Multi-region, multi-cluster deployment** — Phase 3 is single-cluster.
- **Customer-facing self-service portal** beyond the support submission form
  (e.g., ticket status page, account management).
- **Analytics / BI dashboards** for business users — observability in Phase 3
  is operational, not analytical.
- **New knowledge-base content authoring workflow** — the KB content from
  Phase 2 is reused.
- **Cost optimization of LLM inference** — Phase 3 forecasts cost; Phase 4
  optimizes it.

---

## Dependencies from Phase 2

Phase 3 inherits and depends on the following Phase 2 artifacts. A Phase 3 task
fails if any of these are incomplete or broken on the Phase 3 starting commit.

**Functional Dependencies**

- Fully-migrated PostgreSQL schema with `customers`, `tickets`, `interactions`,
  and `customer_memory` tables.
- OpenAI Agents SDK wiring for the three agents (intent, response, escalation)
  with structured tool schemas.
- Kafka topic definitions and schema contracts for inbound and outbound events.
- FastAPI backend with authenticated endpoints, OpenAPI schema, and existing
  health endpoints.
- Knowledge base content and search tooling used by the response agent.

**Infrastructure Dependencies**

- Kubernetes manifest scaffolding (Deployment, Service, ConfigMap, Secret stubs)
  for every service.
- Docker Compose configuration for local development.
- Database migrations framework with Phase 2 baseline migration.
- Prometheus metrics instrumentation in the FastAPI backend.

**Governance Dependencies**

- Phase 2 Constitution (v2.0.0) — every Phase 2 principle remains in force.
- Phase 3 Constitution (v3.0.0) — ratified 2026-04-17, binding for this phase.
- Prior ADRs covering event-driven architecture, encryption at rest, and agent
  tool design.

**Assumed Operational Baselines (Carried Over)**

- Developer workflow with SDD artifacts (`specs/`, `history/prompts/`,
  `history/adr/`).
- CI runner availability (GitHub Actions or equivalent) for PR checks.
- Access to a managed PostgreSQL and Kafka cluster (or equivalent in staging).
- Access to an OpenAI API key with sufficient quota for 24-hour test volume.

**Known Phase 2 Gaps That Phase 3 Must Close**

- Kafka consumers in Phase 2 exist as scaffolds without real processing logic.
- Gmail and WhatsApp integrations in Phase 2 are CLI simulators only.
- The web form in Phase 2 is a wireframe; no production build exists.
- No HorizontalPodAutoscaler definitions exist for any service.
- No NetworkPolicy is defined; the cluster is default-allow.
- No external secret store is wired up; Phase 2 uses in-cluster Secret objects.
- No end-to-end tests exist that exercise a full inbound-to-outbound loop
  through real external APIs.

---

## High-Level Architecture (Text Diagram)

```
                         ┌──────────────────────┐
                         │  External Customers  │
                         └──────────┬───────────┘
                                    │
           ┌────────────────────────┼────────────────────────┐
           │                        │                        │
    ┌──────▼──────┐         ┌───────▼────────┐       ┌───────▼────────┐
    │  Gmail API  │         │ WhatsApp       │       │ Next.js        │
    │  (OAuth 2.0 │         │ (Twilio        │       │ Web Form       │
    │  + Pub/Sub) │         │  Sandbox)      │       │ (public)       │
    └──────┬──────┘         └───────┬────────┘       └───────┬────────┘
           │ push                   │ signed webhook          │ HTTPS
           ▼                        ▼                         ▼
    ┌─────────────────────────────────────────────────────────────┐
    │              NGINX Ingress Controller (TLS)                  │
    │         Rate limiting · Routing · mTLS termination           │
    └────┬──────────────────┬──────────────────┬──────────────────┘
         │                  │                  │
    ┌────▼─────────┐  ┌─────▼───────────┐  ┌───▼────────────┐
    │ Gmail        │  │ WhatsApp        │  │ Web Form       │
    │ Integration  │  │ Integration     │  │ API handler    │
    │ Service      │  │ Service         │  │ (FastAPI)      │
    │ · OAuth mgmt │  │ · Signature chk │  │ · CSRF         │
    │ · watch mgmt │  │ · Outbound tpl  │  │ · Rate limit   │
    │ · dedup      │  │ · dedup         │  │ · Validation   │
    └──────┬───────┘  └────────┬────────┘  └───────┬────────┘
           │                   │                   │
           └───────────────────┼───────────────────┘
                               │   publish
                               ▼
                  ┌────────────────────────────┐
                  │   Apache Kafka (3 brokers) │
                  │   inbound.email            │
                  │   inbound.whatsapp         │
                  │   inbound.webform          │
                  │   tickets.*                │
                  │   *.dlq                    │
                  └─────────────┬──────────────┘
                                │ consume
          ┌─────────────────────┼──────────────────────┐
          │                     │                      │
    ┌─────▼────────┐      ┌─────▼──────────┐    ┌──────▼───────┐
    │ Ingest       │      │ Response       │    │ DLQ          │
    │ Consumer     │      │ Consumer       │    │ Handler      │
    │ (idempotent) │      │ (idempotent)   │    │ (retry/park) │
    └─────┬────────┘      └────┬───────────┘    └──────┬───────┘
          │                    │                       │
          │ agent tool calls   │ agent tool calls      │
          ▼                    ▼                       │
    ┌──────────────────────────────────┐               │
    │   OpenAI Agents SDK (in-service) │               │
    │   Intent · Response · Escalation │               │
    └──────────────┬───────────────────┘               │
                   │                                   │
                   │ read/write via tools              │
                   ▼                                   ▼
    ┌─────────────────────────────────────────────────────────┐
    │                     PostgreSQL                           │
    │  customers · tickets · interactions · customer_memory    │
    │  processed_messages · gmail_checkpoints · audit logs     │
    │        (PII encrypted at rest via pgcrypto)              │
    └────────────────────────┬────────────────────────────────┘
                             │
         ┌───────────────────┼──────────────────────────────┐
         │                   │                              │
    ┌────▼──────┐     ┌──────▼─────────┐          ┌─────────▼──────┐
    │ Prometheus│     │ Loki (logs)    │          │ Tempo (traces) │
    │ (metrics) │     │                │          │                │
    └────┬──────┘     └──────┬─────────┘          └─────────┬──────┘
         │                   │                              │
         └──────────────┬────┴──────────────────────────────┘
                        ▼
                  ┌──────────────┐
                  │   Grafana    │
                  │  Dashboards  │
                  │   + Alerts   │
                  └──────────────┘

    ──────────────────────────────────────────────────────────
    Kubernetes cluster (staging) · HPA on every Deployment
    NetworkPolicy: default-deny · External Secrets Operator
    Egress allowlist: Gmail · Twilio · OpenAI · pkg registries
    ──────────────────────────────────────────────────────────

    Continuous side-car during 24h test:
      ┌────────────────────┐    ┌────────────────────┐
      │ Synthetic Traffic  │    │ Chaos Injector     │
      │ Generator          │    │ (pod kill, API     │
      │ (40/35/25 mix)     │    │  throttle, secret  │
      │                    │    │  rotation)         │
      └──────────┬─────────┘    └─────────┬──────────┘
                 │                        │
                 ▼                        ▼
                     feeds into live channels & cluster
                                 │
                                 ▼
                        ┌─────────────────┐
                        │   Scorecard     │
                        │ (pass/fail × 20)│
                        └─────────────────┘
```

**Flow summary**: external customer → channel provider → signed webhook or push →
channel-specific integration service → Kafka → idempotent consumer → agent tool
calls → PostgreSQL → outbound response through the same channel, with every hop
carrying the same `correlation_id` and emitting metrics, logs, and traces to the
observability stack.

---

## Risks & Mitigation

### Risk 1 — External API Instability During the 24-Hour Test

**Description**: Gmail, Twilio, or OpenAI experiences an outage or rate-limit
spike during the 24-hour window, breaking the test through no fault of our
system.

**Impact**: High — a blocked 24-hour test delays Phase 3 completion by at least
another 24 hours per retry.

**Likelihood**: Medium — any given 24-hour window has a non-trivial chance of
touching at least one external incident.

**Mitigation**:
- Circuit breakers with exponential backoff on every external call.
- DLQ absorbs transient failures; scorecard permits DLQ to be non-zero *during*
  the test, only terminal state at T+24h matters.
- Pre-test verification step pings every dependency's status page; if a declared
  incident is in progress, the test is postponed.
- Retries are observable: dashboards show retry rate per external dependency.

### Risk 2 — Cross-Channel Identity Mismatch

**Description**: Identity resolution rules fail in edge cases (shared phone,
typo in email), causing one customer's context to leak into another's or
fragmenting a single customer into multiple records.

**Impact**: High — a privacy leak is a P0 incident; fragmentation undermines
cross-channel memory, the key product differentiator.

**Likelihood**: Medium — edge cases are unavoidable without a verified identity
system.

**Mitigation**:
- Deterministic resolution rules codified and unit-tested.
- Conservative default: when ambiguous, create a new record and flag for review
  rather than merging.
- Sampled cross-channel audit (200 customers) is an SC pass criterion.
- PII access audit log enables post-hoc detection of any leak.

### Risk 3 — Secret Rotation Causes Mid-Run Disruption

**Description**: The planned hour-18 secret rotation triggers service restarts
or authentication failures, breaching uptime SLO.

**Impact**: High — a single rotation incident can fail SC-010 (uptime) and
SC-018 (zero P0/P1).

**Likelihood**: Medium — rotation is inherently a change event.

**Mitigation**:
- Short-lived-token pattern where possible (tokens refresh automatically).
- SIGHUP-reload pattern where tokens cannot be short-lived.
- Dry-run rotation executed in a pre-flight test the day before the 24h run.
- Rotation event produces an explicit trace; dashboards show before/after
  token version.

### Risk 4 — Kubernetes Cluster Resource Starvation Under Spike

**Description**: Synthetic traffic spikes to 500 msg/min (or the chaos scenario
3000 msg/min) exceed cluster capacity before HPA can scale out.

**Impact**: Medium — likely causes a latency SLO breach rather than a full
outage.

**Likelihood**: Medium — HPA reaction time is typically 60–120 seconds.

**Mitigation**:
- Over-provision baseline replicas to absorb 2× peak without scaling.
- HPA configured with aggressive scale-up behavior and conservative scale-down.
- Pre-flight load test (k6 spike scenario) executed and tuned before the 24h run.
- Cluster autoscaler enabled at the node level as a second line of defense.

### Risk 5 — Observability Gaps Hide Real Failures

**Description**: A silent failure mode (e.g., a Kafka consumer group rebalance
that drops one partition for 30 seconds) occurs but is not captured by metrics
or traces, and the scorecard falsely reports a pass.

**Impact**: Critical — a false-pass scorecard is worse than a clean fail.

**Likelihood**: Low–Medium — observability is designed in, but gaps are always
possible.

**Mitigation**:
- Scorecard cross-references multiple independent sources (metrics, DB row
  counts, external API delivery confirmations).
- Manual spot-check of 50 random customer interactions end-to-end post-run.
- Chaos harness intentionally injects known-detectable failures as observability
  canaries.

### Risk 6 — Agent Cost Overrun

**Description**: Real traffic produces larger prompts or more tool-call
iterations than forecast, blowing past the ±15% cost variance threshold
(SC-017).

**Impact**: Medium — fails a scorecard criterion, but not a safety issue.

**Likelihood**: Medium — cost forecasting is inherently estimated.

**Mitigation**:
- Per-interaction cost ceiling enforced in the agent runtime; interactions
  exceeding 2× median are truncated and escalated.
- Live cost dashboard with threshold alert at 50% of budget burn.
- Forecast is re-calibrated weekly during pre-test load runs.

### Risk 7 — DLQ Depth Never Drains to Zero

**Description**: The test ends with a non-empty DLQ because some edge-case
poison messages accumulate and no automated replay handler exists.

**Impact**: Medium — fails SC-016 directly.

**Likelihood**: Medium — real traffic always produces unexpected payload shapes.

**Mitigation**:
- Dedicated `dlq-handler` service with automatic replay for transient failures
  and parked-inspection queue for payload-schema failures.
- Payload-schema failures are fixed via schema-evolution migrations, not
  one-off patches.
- Pre-test chaos run exercises the DLQ explicitly to validate the handler.

### Risk 8 — Staging Environment Drifts from Production Intent

**Description**: Shortcuts taken in staging (smaller DB, relaxed network
policy, disabled signature verification for convenience) mean a passing 24h
test does not translate to production readiness.

**Impact**: High — a false sense of readiness is the worst possible outcome of
a gate.

**Likelihood**: Medium — time pressure tempts shortcuts.

**Mitigation**:
- Staging Kubernetes manifests are the same ones intended for production
  (managed via Kustomize overlays; only environment-specific values differ).
- Security controls (signatures, mTLS, NetworkPolicy) are never disabled in
  staging.
- Constitution prohibits CLI simulators and in-memory state in staging; CI
  enforces.

### Risk 9 — Team Fatigue During 24-Hour Run

**Description**: The team is required to babysit the 24-hour test, leading to
exhaustion-driven errors (misclicks, wrong commands) that corrupt the run.

**Impact**: High — can fail SC-018 through human error.

**Likelihood**: Medium if unprepared; Low with rotation.

**Mitigation**:
- Explicit on-call rotation: 4-hour shifts, clear handoff checklist.
- All interventions are scripted and reviewed in advance; no ad-hoc debugging
  inside the run without a second pair of eyes.
- If an intervention outside the runbook is required, the run is aborted and
  restarted rather than salvaged.

### Risk 10 — Regulatory / Compliance Blocker Late in Phase

**Description**: A legal or privacy review late in Phase 3 surfaces a
requirement (e.g., specific data residency, deletion SLA < 30 days) that the
current design does not meet.

**Impact**: Medium–High — may require rework depending on the gap.

**Likelihood**: Low — Phase 3 targets GDPR-aligned behaviors preemptively.

**Mitigation**:
- Compliance review is scheduled *before* the 24-hour test is run.
- Retention, deletion, and audit-log requirements are implemented as
  first-class features, not bolt-ons.
- Formal certification audit is explicitly deferred to Phase 4, preventing
  scope creep.

---

## Assumptions

- The organization has a Google Workspace mailbox designated for support, with
  admin consent to grant the required Gmail API scopes and to configure a
  Pub/Sub push subscription.
- The organization has a Twilio account with WhatsApp Sandbox enabled and a
  sandbox keyword configured for customer opt-in during testing.
- A staging Kubernetes cluster with at least 32 vCPU and 64 GiB RAM of
  schedulable capacity is available for the 24-hour test.
- Phase 2 deliverables are merged to the starting commit of Phase 3 and pass
  Phase 2 acceptance criteria.
- The team has budgetary approval for 24 hours of OpenAI API spend at forecast
  rates, plus a 50% contingency.
- Synthetic test customer data is acceptable for the 24-hour test; no real
  customer PII is used.
- The 24-hour test may be run multiple times if required; each retry starts
  from a freshly provisioned staging environment.
- Constitution v3.0.0 governs all Phase 3 work; amendments follow the process
  defined therein.
- The single feature branch for Phase 3 is `001-phase3-integration`; sub-
  feature work is organized as tasks under this spec, not as additional
  feature directories.

---

## Definition of Done (Phase 3)

Phase 3 is considered complete when **all** of the following are true:

1. All three channels (Gmail, WhatsApp, Web Form) are live on staging with real
   external credentials and process real end-to-end interactions.
2. All Phase 2 scaffolded consumers are replaced with production-grade,
   idempotent, DLQ-enabled implementations.
3. The full system is deployed to Kubernetes using reviewed, versioned
   manifests; every service has HPA, health probes, NetworkPolicy, and an
   ExternalSecret definition.
4. The observability stack (metrics, logs, traces, dashboards, alerts) is
   operational and validated against a real troubleshooting scenario.
5. The CI/CD pipeline runs on every PR and on every merge to the main branch.
6. The 24-hour multi-channel chaos test has been executed successfully on
   staging, with a committed scorecard showing every pass criterion (SC-010
   through SC-020) green.
7. Runbooks for every integrated channel and the on-call playbook are written
   and reviewed.
8. A Phase 3 retrospective has been recorded, listing lessons learned and a
   prioritized backlog for Phase 4.
