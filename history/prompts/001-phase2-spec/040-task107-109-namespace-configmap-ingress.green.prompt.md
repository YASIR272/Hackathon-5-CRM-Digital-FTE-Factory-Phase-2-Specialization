---
id: 040
title: K8s Namespace ConfigMap Ingress Manifests
stage: green
date: 2026-04-13
surface: agent
model: claude-sonnet-4-6
feature: 001-phase2-spec
branch: 001-phase2-spec
user: YASIR272
command: /sp.implement
labels: ["kubernetes", "namespace", "configmap", "ingress"]
links:
  spec: specs/001-phase2-spec/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - deployments/k8s/namespace.yaml
  - deployments/k8s/configmap.yaml
  - deployments/k8s/ingress.yaml
  - specs/001-phase2-spec/tasks.md
tests:
  - null
---

## Prompt

TASK-107 + TASK-108 + TASK-109 (3-Task Bundle)
You are doing strictly only TASK-107, TASK-108, and TASK-109. Do NOT skip any task.
TASK-107:

Create file: deployments/k8s/namespace.yaml — minimal Namespace manifest for crm-digital.

TASK-108:

Create file: deployments/k8s/configmap.yaml — minimal ConfigMap for common env vars (DATABASE_URL, KAFKA_BOOTSTRAP_SERVERS, APP_ENV etc.).

TASK-109:

Create file: deployments/k8s/ingress.yaml — minimal Ingress manifest (optional, with basic rules for api and web if needed).

Strict Rules:

Keep all manifests very minimal and clean.
Use standard API versions.
Do NOT add complex annotations or TLS yet.

## Response snapshot

Created 3 minimal Kubernetes infrastructure manifests:
1. **namespace.yaml** (T107): Namespace `crm-digital` with project and phase labels
2. **configmap.yaml** (T108): ConfigMap `api-config` with DATABASE_URL (pointing to postgres-service), KAFKA_BOOTSTRAP_SERVERS (kafka-service:9092), APP_ENV, LOG_LEVEL
3. **ingress.yaml** (T109): Ingress with two path rules — /api to api-service:8000, / to web-service:3000

Marked T088, T102, T103 as complete in tasks.md.

## Outcome

- Impact: 3 K8s infrastructure manifests created — namespace, shared config, and ingress routing
- Tests: No tests (infrastructure manifests)
- Files: 3 created, 1 updated (tasks.md)
- Next prompts: TASK-110 onwards (remaining K8s manifests — secrets template, gmail/whatsapp/web deployments, prometheus, grafana)
- Reflection: ConfigMap references internal K8s service names (postgres-service, kafka-service) matching previously created headless services

## Evaluation notes (flywheel)

- Failure modes observed: None
- Graders run and results (PASS/FAIL): PASS - all 3 files with correct API versions
- Prompt variant (if applicable): 3-task bundle pattern
- Next experiment: Continue with remaining K8s manifests (secrets, integration deployments, monitoring)
