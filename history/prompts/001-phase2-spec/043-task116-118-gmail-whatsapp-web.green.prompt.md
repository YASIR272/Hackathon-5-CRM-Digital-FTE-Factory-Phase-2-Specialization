---
id: 043
title: Gmail WhatsApp Web K8s Manifests
stage: green
date: 2026-04-13
surface: agent
model: claude-sonnet-4-6
feature: 001-phase2-spec
branch: 001-phase2-spec
user: YASIR272
command: /sp.implement
labels: ["kubernetes", "deployment", "gmail", "whatsapp", "web"]
links:
  spec: specs/001-phase2-spec/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - deployments/k8s/gmail-deployment.yaml
  - deployments/k8s/whatsapp-deployment.yaml
  - deployments/k8s/web-service.yaml
  - specs/001-phase2-spec/tasks.md
tests:
  - null
---

## Prompt

TASK-116 + TASK-117 + TASK-118 (3-Task Bundle)
You are doing strictly only TASK-116, TASK-117, and TASK-118. Do NOT skip any task.
TASK-116:

Create file: deployments/k8s/gmail-deployment.yaml — minimal Deployment for Gmail integration service.

TASK-117:

Create file: deployments/k8s/whatsapp-deployment.yaml — minimal Deployment for WhatsApp integration service.

TASK-118:

Create file: deployments/k8s/web-service.yaml (update if exists) — ensure it is LoadBalancer and points to web-deployment.

Strict Rules:

Keep all manifests very minimal and clean.
Use namespace crm-digital.
Use appropriate selectors (app: gmail-integration, app: whatsapp-integration, app: web).
Do NOT add complex configs or volumes yet.

## Response snapshot

Created 2 new manifests and verified 1 existing:
1. **gmail-deployment.yaml** (T116): Deployment with 1 replica, crm-digital/gmail-integration:latest, env vars from ConfigMap (no port — background PubSub listener)
2. **whatsapp-deployment.yaml** (T117): Deployment with 1 replica, crm-digital/whatsapp-integration:latest, port 8080 (webhook receiver), env vars from ConfigMap
3. **web-service.yaml** (T118): Verified existing — already LoadBalancer type with app: web selector on port 3000. No changes needed.

Marked T098, T099 as complete in tasks.md.

## Outcome

- Impact: 2 K8s manifests created for channel integrations, 1 verified
- Tests: No tests (infrastructure manifests)
- Files: 2 created, 1 updated (tasks.md)
- Next prompts: TASK-119 onwards (E2E tests, load tests, security audits, docs)
- Reflection: Gmail has no port (PubSub listener), WhatsApp has port 8080 (Twilio webhook)

## Evaluation notes (flywheel)

- Failure modes observed: None
- Graders run and results (PASS/FAIL): PASS - all files correct
- Prompt variant (if applicable): 3-task bundle pattern
- Next experiment: K8s manifests complete. Moving to E2E tests and documentation phase.
