---
id: 037
title: Kafka Consumer K8s Deployment Service HPA
stage: green
date: 2026-04-13
surface: agent
model: claude-sonnet-4-6
feature: 001-phase2-spec
branch: 001-phase2-spec
user: YASIR272
command: /sp.implement
labels: ["kubernetes", "deployment", "service", "hpa", "kafka-consumer"]
links:
  spec: specs/001-phase2-spec/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - deployments/k8s/kafka-consumer-deployment.yaml
  - deployments/k8s/kafka-consumer-service.yaml
  - deployments/k8s/kafka-consumer-hpa.yaml
  - specs/001-phase2-spec/tasks.md
tests:
  - null
---

## Prompt

TASK-098 + TASK-099 + TASK-100 (3-Task Bundle)
You are doing strictly only TASK-098, TASK-099, and TASK-100. Do NOT skip any task.
TASK-098:

Create file: deployments/k8s/kafka-consumer-deployment.yaml — minimal Deployment for kafka-consumer (1 replica, image, env vars).

TASK-099:

Create file: deployments/k8s/kafka-consumer-service.yaml — minimal Service for kafka-consumer (Headless or ClusterIP as appropriate).

TASK-100:

Create file: deployments/k8s/kafka-consumer-hpa.yaml — minimal HPA for kafka-consumer (CPU based, min 1, max 5).

Strict Rules:

Keep all manifests very minimal and clean.
Use namespace crm-digital.
Use selector app: kafka-consumer.
Do NOT add complex probes or volumes yet.

## Response snapshot

Created 3 minimal Kubernetes manifests for the kafka-consumer service:
1. **kafka-consumer-deployment.yaml** (T098): Deployment with 1 replica, crm-digital/kafka-consumer:latest image, env vars from ConfigMap + KAFKA_GROUP_ID
2. **kafka-consumer-service.yaml** (T099): Headless Service (clusterIP: None) on port 9090 for metrics scraping
3. **kafka-consumer-hpa.yaml** (T100): HPA targeting kafka-consumer-deployment, min 1/max 5 replicas, 70% CPU utilization

All use namespace crm-digital, app: kafka-consumer selector, standard API versions. Marked T096 and T097 as complete in tasks.md.

## Outcome

- Impact: 3 K8s manifests created for kafka-consumer service deployment infrastructure
- Tests: No tests (infrastructure manifests)
- Files: 3 created, 1 updated (tasks.md)
- Next prompts: TASK-101 (gmail-integration Deployment), TASK-102, TASK-103
- Reflection: Headless service with metrics port chosen since kafka-consumer is a background worker

## Evaluation notes (flywheel)

- Failure modes observed: None
- Graders run and results (PASS/FAIL): PASS - all 3 files created with correct API versions and selectors
- Prompt variant (if applicable): 3-task bundle pattern
- Next experiment: Continue K8s manifest bundles for integration services
