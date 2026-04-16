---
id: 049
title: Fix Bundle POST Endpoints and Kafka Healthcheck
stage: green
date: 2026-04-14
surface: agent
model: claude-sonnet-4-6
feature: 001-phase2-spec
branch: 001-phase2-spec
user: YASIR272
command: user-prompt
labels: ["bugfix", "crud", "kafka", "config"]
links:
  spec: null
  ticket: null
  adr: null
  pr: null
files:
  - services/api/crud.py
  - services/api/config.py
tests:
  - Manual verification: POST /customers/ returns 200 OK with valid JSON
  - Manual verification: All 6 Docker containers running and healthy
---

## Prompt

Fix Bundle: POST Endpoints + Kafka Healthcheck. Fix 1: Make POST endpoints basic working — Update services/api/crud.py so create_customer and create_ticket return a minimal dict (not None). Fix 2: Clean Kafka healthcheck — fix healthcheck for kafka-2 and kafka-3 so they check their own ports. Fix 3: Minor cleanup — Ensure DB name is consistent (crm_phase2) across docker-compose and config.

## Response snapshot

Updated crud.py: create_customer and create_ticket now return minimal dicts with uuid, matching their response schemas. Kafka healthchecks were already correct (each broker checks its own port 9092/9093/9094), all 3 brokers healthy. Fixed config.py default postgres_db from "crm_digital_fte" to "crm_phase2" for consistency. POST /customers/ now returns 200 OK with valid JSON response. All 6 containers running.

## Outcome

- Impact: POST endpoints now functional, DB config consistent across stack
- Tests: Manual POST /customers/ returns 200 OK; all 6 containers healthy
- Files: 2 files modified (crud.py, config.py)
- Next prompts: Run full e2e test suite, verify POST /tickets/ endpoint, load testing
- Reflection: Kafka healthchecks were already correct — always verify before changing. Small config inconsistencies (DB name) can cause silent failures.

## Evaluation notes (flywheel)

- Failure modes observed: POST endpoints returning None caused 500 errors; DB name mismatch between config and docker-compose
- Graders run and results (PASS/FAIL): Manual verification PASS — POST 200 OK, all containers healthy
- Prompt variant (if applicable): null
- Next experiment (smallest change to try): Add automated integration tests for POST endpoints to catch regressions
