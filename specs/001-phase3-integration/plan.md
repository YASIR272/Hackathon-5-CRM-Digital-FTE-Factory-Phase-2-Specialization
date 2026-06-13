# Implementation Plan: Phase 3 — Integration

**Branch**: `001-phase3-integration` | **Date**: 2026-04-20 | **Spec**: [spec.md](./spec.md)
**Constitution**: `specs/sp.constitution.md` (v3.0.0)

---

## 1. Summary

Phase 3 turns the Phase 2 scaffolding into a **live, production-grade integration**. Three
real customer channels (Gmail, Twilio WhatsApp Sandbox, Next.js web form) go live on a
Kubernetes cluster, backed by real Kafka consumers, full observability, and security
controls. The phase ends with a single binary completion gate: a **24-hour multi-channel
chaos test** that must pass without message loss, SLO breach, or human rescue.

The plan is sequenced so that foundations (database, secrets, observability, deployment)
land **before** any channel goes live. Channels are brought up one at a time in order of
blast radius (Web Form → Gmail → WhatsApp). Load and chaos testing start small (1h → 8h)
before committing to the 24-hour run. No new agents, no new channels, no new business
features — Phase 3 is pure integration and hardening.

---

## 2. Major Work Streams

The work is grouped into **five** streams. Streams 1 and 2 run first and serially;
Streams 3, 4, and 5 overlap once the foundation is in place.

### Stream A — Foundational Hardening
Database migrations for idempotency (`processed_messages`), Gmail checkpoints, PII
encryption via pgcrypto, secret rotation log, identity-resolution rules. PII redaction
library. External Secrets Operator installed. This stream is purely internal — no
external traffic is touched.

### Stream B — Platform & Observability
Kustomize-based K8s manifests, NGINX ingress, cert-manager, NetworkPolicy (default-deny),
HPA on every deployment, external secret store wiring, Prometheus + Grafana + Loki +
Tempo stack, OpenTelemetry instrumentation, GitHub Actions CI/CD with Trivy and signed
images. This stream must finish before any channel goes live, so the first customer
packet is visible end-to-end on day one.

### Stream C — Channel Go-Lives (one at a time)
Web Form first (lowest risk, no inbound external API), then Gmail (OAuth + Pub/Sub +
watch renewal + thread-preserving replies), then WhatsApp (signed webhook + 24-hour
session window + approved templates). Each channel exits only when its User Story in
spec.md passes end-to-end with real credentials.

### Stream D — Real Event Processing
Promote Phase 2's scaffolded Kafka consumers to production implementations: idempotent
ingest consumer, response consumer, DLQ handler service. Dedup via `processed_messages`
keyed on `message_id`. DLQ depth is alerted and actively drained.

### Stream E — Validation (Load, Chaos, 24-Hour Gate)
k6 scripts for sustained / spike / soak traffic. Chaos scenarios (pod kill, API
throttling, secret rotation, rolling restart). Progressive soak runs: 1h → 4h → 8h
dress rehearsal → **24-hour gate**. Scorecard harness produces machine-readable
pass/fail against SC-010 through SC-020.

---

## 3. Key Milestones

Milestones are strictly sequential; each has one clear exit test. The final milestone
(M6) is the binary Phase 3 gate.

### M0 — Baseline & Setup
Phase 2 regression suite green on the starting commit. Staging K8s cluster reserved.
External accounts verified (Google Workspace mailbox + Pub/Sub, Twilio Sandbox number,
OpenAI key with 24h budget). ADRs drafted for external secret store and chaos framework.
**Exit**: baseline metrics captured, all external accounts respond to smoke pings.

### M1 — Foundation Ready (Stream A + B)
All new migrations applied and reversible. External Secrets Operator live. Redaction
library packaged. K8s manifests deployed with Phase 2 services running under K8s (no
functional change yet). Full observability stack reachable; a test request produces a
visible trace in Tempo and a correlated log in Loki. CI/CD runs on every PR.
**Exit**: synthetic curl to a dummy endpoint produces a full trace + correlated log +
metrics, and HPA demonstrates scale-up on CPU load.

### M2 — Web Form Live (first channel)
Next.js 14 production build deployed. FastAPI `/api/webform` with CSRF, rate limit,
Pydantic v2 validation, reCAPTCHA v3. Real ingest consumer, real response consumer, DLQ
handler service. Playwright E2E test green.
**Exit**: User Story 3 passes end-to-end on staging with real inputs; submission survives
a pod-kill during processing with zero message loss.

### M3 — Gmail Live (second channel)
OAuth 2.0 flow, Pub/Sub push subscription with OIDC verification, watch renewer CronJob,
historyId checkpointing, thread-preserving outbound replies. Duplicate-push test passes.
**Exit**: User Story 1 passes end-to-end. External Gmail → threaded reply within 30s.
Duplicate push creates no second ticket. Watch renewal runs clean without operator action.

### M4 — WhatsApp Live (third channel)
Twilio webhook with `X-Twilio-Signature` verification (403 on failure, logged to security
events). MessageSid dedup. Session-template outbound sender respecting the 24-hour
WhatsApp window. Sandbox onboarding documented.
**Exit**: User Story 2 passes end-to-end. Unsigned webhook is rejected 403.

### M5 — Cross-Channel, Load, and 8-Hour Dress Rehearsal
Cross-channel E2E: one customer → all three channels → unified memory. k6 sustained
(1000 msg/min × 30m), spike (0 → 3000 msg/min), soak (500 msg/min × 4h). Chaos
scenarios implemented and rehearsed individually, then combined in an 8-hour dress
rehearsal with live traffic and chaos injection.
**Exit**: Cross-channel E2E green. All load scenarios meet targets. 8-hour dress
rehearsal shows ≥ 10 of 11 gate criteria green; every red is root-caused and fixed
before M6 starts.

### M6 — The 24-Hour Multi-Channel Chaos Gate *(binary completion gate)*
Fresh staging namespace. Synthetic generator: 40/35/25 channel mix, 100 msg/min baseline,
500 msg/min spikes every 2h, 20% multi-channel customers. Continuous chaos: pod kills,
API throttling, rolling restart at T+12h, secret rotation at T+18h. On-call rotation:
six 4-hour shifts. All interventions are pre-scripted from M5 runbooks.
**Exit (the gate)**: SC-010 through SC-020 **all green** on the automated scorecard at
T+24h. Post-run spot-check of 50 random interactions confirms no silent failures.
A failed run is not patched mid-flight; it is aborted, root-caused, fixed, and rerun fresh.

### M7 — Closeout
Runbook + on-call playbook finalized. Chaos test report committed with scorecard and
lessons learned. Phase 3 retrospective + Phase 4 backlog drafted. Team lead and security
reviewer sign off.

---

## 4. Dependencies from Phase 2

Phase 3 starts on top of a green Phase 2 baseline. These artifacts must be in place on
the starting commit:

- **Database schema**: `customers`, `tickets`, `interactions`, `customer_memory` tables
  with Phase 2 baseline migration applied.
- **Agents**: OpenAI Agents SDK wired for the three agents (intent, response, escalation)
  with structured tool schemas.
- **Kafka**: topic definitions (`inbound.*`, `tickets.*`, `outbound.*`, `*.dlq`) and
  event schema contracts.
- **FastAPI backend**: authenticated endpoints, OpenAPI schema, existing health checks,
  Prometheus instrumentation.
- **Knowledge base**: content and search tooling used by the response agent.
- **K8s scaffolding**: Deployment / Service / ConfigMap / Secret stubs per service.
- **Docker Compose**: working local-dev configuration.
- **CI**: GitHub Actions runner available.

**Known Phase 2 gaps Phase 3 must close** (these are not blockers — they are the work):
Kafka consumers are scaffolds, Gmail and WhatsApp are CLI simulators, the web form is a
wireframe, there are no HPAs or NetworkPolicies, and no external secret store is wired up.

---

## 5. High-Level Timeline Estimate

Timeline is in **engineer-days of focused work**, assuming 2–3 engineers working in
parallel where the milestone allows. This is capacity, not a deadline.

| Milestone | Scope                                                        | Eng-days |
|-----------|--------------------------------------------------------------|----------|
| M0        | Baseline verification, ADRs, external accounts               | 2        |
| M1        | Foundations + platform + observability + CI/CD               | 9        |
| M2        | Web form go-live + real consumers + DLQ handler              | 5        |
| M3        | Gmail live                                                   | 4        |
| M4        | WhatsApp live                                                | 3        |
| M5        | Cross-channel + load + chaos + 8h dress rehearsal            | 5        |
| M6        | 24-hour gate + scorecard                                     | 1.5      |
| M7        | Closeout                                                     | 1        |
| **Total** |                                                              | **~30.5** |

Add **30% buffer** for an unfamiliar integration phase → plan ~40 eng-days. Budget for
**up to two** gate attempts; a failed M6 costs roughly 2 additional eng-days (24h clock
time + analysis + fix + fresh run). The last three milestones (M5, M6) cannot be
compressed below ~2 days of clock time because the dress rehearsal is 8 hours and the
gate itself is 24 hours — both must run serially on staging.

Critical path: **M0 → M1 → M2 → M3 → M4 → M5 → M6 → M7**. Only M1 parallelizes
internally (Streams A and B can be split across engineers).

---

## 6. Risks & Mitigation

| # | Risk                                       | Mitigation                                                                   |
|---|--------------------------------------------|------------------------------------------------------------------------------|
| 1 | External API outage during 24h run         | Pre-flight status-page scan; circuit breakers + DLQ absorb transient failures |
| 2 | Cross-channel identity mismatch            | Deterministic rules unit-tested in M1; ambiguous cases split and flag, never silent merge |
| 3 | Secret rotation disrupts the run mid-stream | Rotation rehearsed as a chaos scenario in M5; SIGHUP reload and short-lived tokens are first-class patterns |
| 4 | Cluster resource starvation under spike    | Baseline over-provisioning + aggressive HPA; node autoscaler as second line; k6 spike tunes both in M5 |
| 5 | Observability gap hides a real failure     | Scorecard cross-references metrics + DB counts + external-API confirmations; canary failures injected in M5 |
| 6 | Agent cost overrun (± 15% budget breach)   | Per-interaction cost ceiling in agent runtime; live cost dashboard in M1; forecast re-calibrated from M5 dress rehearsal |
| 7 | DLQ fails to drain to zero                 | DLQ handler built in M2; exercised across all channels and chaos scenarios before M6 |
| 8 | Team fatigue during 24h run                | 4-hour shifts × 6; pre-scripted interventions; novel debugging is prohibited during the run |

---

## 7. Constitution Compliance Check

Evaluated against `specs/sp.constitution.md` v3.0.0:

| # | Principle                                       | Status | Evidence                                                     |
|---|-------------------------------------------------|--------|--------------------------------------------------------------|
| I | Real Channel Integration (No Simulation)         | ✅ PASS | M2/M3/M4 go live with real credentials; simulators in unit tests only |
| II | Production Readiness Over Feature Breadth       | ✅ PASS | Zero new agents/channels/features; every milestone is hardening or validation |
| III | 24-Hour Multi-Channel Test is the Gate         | ✅ PASS | M6 is the binary gate; M7 cannot begin until scorecard is green |
| IV | Observability is a Feature                      | ✅ PASS | Full stack delivered in M1 before any channel goes live       |
| V | Security by Default                              | ✅ PASS | Signatures, External Secrets Operator, pgcrypto, mTLS, NetworkPolicy all land in M1 |
| VI | Horizontal Stateless Services                   | ✅ PASS | HPA on every Deployment in M1; state lives in Postgres / Kafka only |
| VII | Event-Driven with Exactly-Once Semantics       | ✅ PASS | `processed_messages` dedup in M1; DLQ handler in M2; idempotent consumers throughout |

**Gate result**: ✅ PASS — no principles violated, no Complexity-Tracking entries needed.
Constitution Check will be re-run at the end of each milestone and before M6 begins.

---

## Notes for Downstream Commands

- `/sp.tasks` will decompose each milestone into testable tasks respecting the
  sequential order above.
- `/sp.analyze` should run after `/sp.tasks` for cross-artifact consistency.
- `/sp.implement` executes in milestone order and must not advance to M(n+1) while any
  M(n) task is still `in_progress`.

📋 Architectural decision detected: external secret store selection (Vault vs. AWS
Secrets Manager vs. 1Password Connect) — run `/sp.adr external-secret-store-selection`.

📋 Architectural decision detected: chaos injection framework (Chaos-Mesh vs. Litmus) —
run `/sp.adr chaos-framework-selection`.
