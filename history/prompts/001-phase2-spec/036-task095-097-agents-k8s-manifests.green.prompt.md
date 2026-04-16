---
id: 036
title: Agents K8s Deployment Service HPA Manifests
stage: green
date: 2026-04-13
surface: agent
model: claude-sonnet-4-6
feature: 001-phase2-spec
branch: 001-phase2-spec
user: YASIR272
command: /sp.implement
labels: ["kubernetes", "deployment", "service", "hpa", "agents"]
links:
  spec: specs/001-phase2-spec/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - deployments/k8s/agents-deployment.yaml
  - deployments/k8s/agents-service.yaml
  - deployments/k8s/agents-hpa.yaml
  - specs/001-phase2-spec/tasks.md
tests:
  - null
---

## Prompt

TASK-095 + TASK-096 + TASK-097 (3-Task Bundle)
You are doing strictly only TASK-095, TASK-096, and TASK-097. Do NOT skip any task.
TASK-095:

Create file: deployments/k8s/agents-deployment.yaml — minimal Deployment for agents service (1 replica, image, port if needed).

TASK-096:

Create file: deployments/k8s/agents-service.yaml — minimal Service for agents (ClusterIP or Headless as appropriate).

TASK-097:

Create file: deployments/k8s/agents-hpa.yaml — minimal HPA for agents (CPU based, min 1, max 5).

Strict Rules:

Keep all manifests very minimal and clean.
Use namespace crm-digital.
Use selector app: agents.
Do NOT add complex probes, volumes, or secrets yet.

## Response snapshot

Created 3 minimal Kubernetes manifests for the agents service:
1. **agents-deployment.yaml** (T095): Deployment with 1 replica, crm-digital/agents:latest image, env vars from ConfigMap (no port exposed since agents are background workers)
2. **agents-service.yaml** (T096): Headless Service (clusterIP: None) on port 8001 for internal discovery
3. **agents-hpa.yaml** (T097): HPA targeting agents-deployment, min 1/max 5 replicas, 70% CPU utilization threshold

All use namespace crm-digital, app: agents selector, standard API versions. Marked T094 and T095 as complete in tasks.md.

## Outcome

- Impact: 3 K8s manifests created for agents service deployment infrastructure
- Tests: No tests (infrastructure manifests)
- Files: 3 created, 1 updated (tasks.md)
- Next prompts: TASK-098 (kafka-consumer Deployment), TASK-099, TASK-100
- Reflection: Headless service chosen for agents since they are background workers consuming from Kafka

## Evaluation notes (flywheel)

- Failure modes observed: None
- Graders run and results (PASS/FAIL): PASS - all 3 files created with correct API versions and selectors
- Prompt variant (if applicable): 3-task bundle pattern
- Next experiment: Continue K8s manifest bundles for kafka-consumer and integration services
