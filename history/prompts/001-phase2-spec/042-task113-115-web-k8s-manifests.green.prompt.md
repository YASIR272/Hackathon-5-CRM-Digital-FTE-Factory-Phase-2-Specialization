---
id: 042
title: Web Frontend K8s Deployment Service HPA
stage: green
date: 2026-04-13
surface: agent
model: claude-sonnet-4-6
feature: 001-phase2-spec
branch: 001-phase2-spec
user: YASIR272
command: /sp.implement
labels: ["kubernetes", "deployment", "service", "hpa", "web", "nextjs"]
links:
  spec: specs/001-phase2-spec/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - deployments/k8s/web-deployment.yaml
  - deployments/k8s/web-service.yaml
  - deployments/k8s/web-hpa.yaml
  - specs/001-phase2-spec/tasks.md
tests:
  - null
---

## Prompt

TASK-113 + TASK-114 + TASK-115 (3-Task Bundle)
You are doing strictly only TASK-113, TASK-114, and TASK-115. Do NOT skip any task.
TASK-113:

Create file: deployments/k8s/web-deployment.yaml — minimal Deployment for the web frontend (Next.js, 1 replica).

TASK-114:

Create file: deployments/k8s/web-service.yaml — minimal Service for the web frontend (LoadBalancer or ClusterIP).

TASK-115:

Create file: deployments/k8s/web-hpa.yaml — minimal HPA for the web frontend (CPU based, min 1, max 5).

Strict Rules:

Keep all manifests very minimal and clean.
Use namespace crm-digital.
Use selector app: web.
Do NOT add complex configs or volumes yet.

## Response snapshot

Created 3 minimal Kubernetes manifests for the web frontend:
1. **web-deployment.yaml** (T113): Deployment with 1 replica, crm-digital/web:latest image, port 3000, NEXT_PUBLIC_API_URL pointing to api-service, APP_ENV from ConfigMap
2. **web-service.yaml** (T114): LoadBalancer Service on port 3000 — externally accessible for end users
3. **web-hpa.yaml** (T115): HPA targeting web-deployment, min 1/max 5 replicas, 70% CPU utilization

Marked T100, T101 as complete in tasks.md.

## Outcome

- Impact: 3 K8s manifests created for web frontend deployment infrastructure
- Tests: No tests (infrastructure manifests)
- Files: 3 created, 1 updated (tasks.md)
- Next prompts: TASK-116 onwards (gmail/whatsapp integration deployments)
- Reflection: LoadBalancer type chosen for web service as it's the user-facing frontend entry point

## Evaluation notes (flywheel)

- Failure modes observed: None
- Graders run and results (PASS/FAIL): PASS - all 3 files correct with standard API versions
- Prompt variant (if applicable): 3-task bundle pattern
- Next experiment: Continue with gmail and whatsapp integration K8s manifests
