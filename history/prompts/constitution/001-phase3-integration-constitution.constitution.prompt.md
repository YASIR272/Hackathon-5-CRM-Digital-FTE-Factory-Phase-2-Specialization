---
id: 001
title: Phase 3 Integration Constitution
stage: constitution
date: 2026-04-17
surface: agent
model: claude-sonnet-4-6
feature: none
branch: main
user: YASIR272
command: /sp.constitution
labels: ["phase-3", "integration", "constitution", "sdd", "observability", "security", "chaos-testing"]
links:
  spec: null
  ticket: null
  adr: null
  pr: null
files:
  - specs/sp.constitution.md
tests:
  - none
---

## Prompt

We have created a new folder named Phase-3-Integration and copied all code from Phase-2-Specialization into it.

Now start Phase 3: Integration using Speckit Driven Development.

Create specs/sp.constitution.md for Phase 3.

This constitution should cover:
- Core Principles for Phase 3 (real channel integrations, production readiness, 24-hour multi-channel test, observability, security, scalability)
- Technology decisions (OpenAI Agents SDK, Gmail API, Twilio WhatsApp Sandbox, Next.js Web Form, real Kafka consumers, Kubernetes deployment)
- Folder structure rules (building on top of Phase 2 structure)
- Security & Compliance rules
- Testing standards (unit, integration, E2E, load testing, and 24-hour chaos test)
- Amendment process

Make it professional, detailed, and consistent with the style of Phase 2 constitution.

After creating the file, show the full content of specs/sp.constitution.md.

End your response exactly with this line:
✅ Phase 3 Constitution created successfully. Ready for sp.specify.

## Response snapshot

Authored `specs/sp.constitution.md` v3.0.0 for Phase 3: Integration, inheriting from
Phase 2 (v2.0.0). Seven core principles codified: Real Channel Integration (no
simulation), Production Readiness over Feature Breadth, the 24-Hour Multi-Channel Test
as binary gate, Observability as a Feature, Security by Default, Horizontal Stateless
Scalability, and Event-Driven Integration with Effective Exactly-Once Semantics.

Technology decisions locked: OpenAI Agents SDK promoted to prod, Gmail API + Cloud
Pub/Sub (live OAuth 2.0, watch() renewal), Twilio WhatsApp Sandbox (signed webhooks),
Next.js 14 App Router web form, real Kafka consumers with dedup table, Kubernetes +
NGINX Ingress + ExternalSecrets, Prometheus/Grafana/Loki/Tempo, GitHub Actions CI/CD.

Folder structure extends Phase 2 additively with new directories for `observability/`,
`tests/chaos/`, `.github/workflows/`, k8s overlays, ingress, HPAs, and NetworkPolicies.

Security & compliance rules tightened: webhook signature verification, Kubernetes
Secrets via External Secrets Operator, pgcrypto for PII at rest, structured log
redaction, default-deny NetworkPolicy, GDPR-aligned retention and audit logging.

Testing standards expanded to six tiers: unit (85% coverage), integration, E2E per
channel + cross-channel, load (k6 sustained/spike/soak), chaos (pod kill, partition,
API throttling), and the 24-hour multi-channel chaos test as the single binary
completion gate with 11 pass criteria.

Amendment process defined with ADR-first workflow, semver version bumps, and sync
impact reporting.

## Outcome

- ✅ Impact: Phase 3 governance artifact established; all subsequent spec/plan/tasks work now anchors to v3.0.0
- 🧪 Tests: N/A (constitution authoring)
- 📁 Files: specs/sp.constitution.md (created/overwritten, ~380 lines)
- 🔁 Next prompts: /sp.specify to define first Phase 3 feature (likely Gmail live integration or 24-hour test harness)
- 🧠 Reflection: Phase 3 distinguishes itself from Phase 2 by treating real integration and the 24h chaos test as binary gates rather than aspirational targets. The constitution explicitly prohibits CLI simulators in non-test environments to prevent regression to Phase 2's scaffolded state.

## Evaluation notes (flywheel)

- Failure modes observed: none
- Graders run and results (PASS/FAIL): N/A
- Prompt variant (if applicable): N/A
- Next experiment (smallest change to try): after `/sp.specify` run, verify that the spec template references constitution v3.0.0 principles (esp. idempotency and observability) in its constraints section
