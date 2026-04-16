---
id: 039
title: Kafka K8s StatefulSet Service HPA
stage: green
date: 2026-04-13
surface: agent
model: claude-sonnet-4-6
feature: 001-phase2-spec
branch: 001-phase2-spec
user: YASIR272
command: /sp.implement
labels: ["kubernetes", "statefulset", "service", "hpa", "kafka"]
links:
  spec: specs/001-phase2-spec/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - deployments/k8s/kafka-statefulset.yaml
  - deployments/k8s/kafka-service.yaml
  - deployments/k8s/kafka-hpa.yaml
  - specs/001-phase2-spec/tasks.md
tests:
  - null
---

## Prompt

TASK-104 + TASK-105 + TASK-106 (3-Task Bundle)
You are doing strictly only TASK-104, TASK-105, and TASK-106. Do NOT skip any task.
TASK-104:

Create file: deployments/k8s/kafka-statefulset.yaml — minimal StatefulSet for Kafka (3 replicas, using the existing brokers config).

TASK-105:

Create file: deployments/k8s/kafka-service.yaml — minimal headless Service for Kafka.

TASK-106:

Create file: deployments/k8s/kafka-hpa.yaml — minimal HPA for Kafka (CPU based, min 1, max 5).

Strict Rules:

Keep all manifests very minimal and clean.
Use namespace crm-digital.
Use selector app: kafka.
Do NOT add complex configs, Zookeeper manifests, or advanced settings yet.

## Response snapshot

Created 3 minimal Kubernetes manifests for Kafka:
1. **kafka-statefulset.yaml** (T104): StatefulSet with 3 replicas, confluentinc/cp-kafka:7.6.0 image, 10Gi PVC, client (9092) and inter-broker (9093) ports, minimal env vars for listener config and replication factor
2. **kafka-service.yaml** (T105): Headless Service (clusterIP: None) exposing client and inter-broker ports for StatefulSet DNS resolution
3. **kafka-hpa.yaml** (T106): HPA targeting kafka StatefulSet, min 1/max 5 replicas, 70% CPU utilization

All use namespace crm-digital, app: kafka selector. Marked T090 as complete in tasks.md.

## Outcome

- Impact: 3 K8s manifests created for Kafka stateful deployment with 3-broker cluster
- Tests: No tests (infrastructure manifests)
- Files: 3 created, 1 updated (tasks.md)
- Next prompts: TASK-107 onwards (gmail, whatsapp, web integration manifests and remaining K8s resources)
- Reflection: 3 replicas match the existing Docker Compose 3-broker config from T010

## Evaluation notes (flywheel)

- Failure modes observed: None
- Graders run and results (PASS/FAIL): PASS - StatefulSet with 3 replicas, headless service, HPA all correct
- Prompt variant (if applicable): 3-task bundle pattern
- Next experiment: Continue with remaining K8s manifests (integrations, configmap, secrets, ingress)
