---
id: 004
title: Foundation Setup T001 to T003
stage: green
date: 2026-04-20
surface: agent
model: claude-sonnet-4-6
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: [phase3, implement, foundation, migrations, scaffolding]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - database/schema.sql
  - database/README.md
  - database/migrations/002_processed_messages.up.sql
  - database/migrations/002_processed_messages.down.sql
  - database/migrations/003_gmail_checkpoints.up.sql
  - database/migrations/003_gmail_checkpoints.down.sql
  - database/migrations/004_secret_rotation_log.up.sql
  - database/migrations/004_secret_rotation_log.down.sql
  - database/migrations/005_pii_access_log.up.sql
  - database/migrations/005_pii_access_log.down.sql
  - database/migrations/006_customer_identity_resolution.up.sql
  - database/migrations/006_customer_identity_resolution.down.sql
  - services/_shared/{logging,identity,otel}/.gitkeep
  - services/dlq-handler/{src,tests}/.gitkeep
  - services/{gmail,whatsapp,kafka-consumer}-integration/{src,tests}/.gitkeep (where empty)
  - web/{src/app,public}/.gitkeep
  - deployments/k8s/{base,overlays/{staging,prod},ingress,hpa,network-policies,secrets}/.gitkeep
  - observability/{prometheus/servicemonitors,grafana/{dashboards,provisioning},loki,tempo}/.gitkeep
  - tests/load/k6/.gitkeep
  - tests/chaos/{scenarios,injectors,generator}/.gitkeep
  - tests/e2e/{gmail,whatsapp,webform,cross_channel}/.gitkeep
  - .github/workflows/.gitkeep
  - docs/{architecture,artifacts}/.gitkeep
  - specs/001-phase3-integration/tasks.md (T006–T010 marked [X])
tests:
  - docker compose up -d --build api (PASS)
  - curl http://localhost:8000/health (HTTP 200, status=ok, 0.21s)
  - SQL migrations not yet run in CI (deferred to sub-phase 2 Testcontainers setup)
---

## Prompt

We are starting implementation of Phase 3: Integration in the Phase-3-Integration folder.
We have:

specs/sp.constitution.md (v3.0.0)
specs/001-phase3-integration/spec.md
specs/001-phase3-integration/plan.md
specs/001-phase3-integration/tasks.md (100 tasks)

Do strictly only these 3 tasks. Do NOT do any other work.
T001: Create the project folder structure for Phase 3 (if any new top-level folders are needed per the plan and constitution). Use .gitkeep files where required. Do not create any code files yet.
T002: Initialize the database directory for Phase 3 (update database/schema.sql header if needed, ensure migrations folder is ready). Keep it minimal.
T003: Add any new foundational database migrations required in Phase 3 (e.g., processed_messages table for idempotency, Gmail checkpoints, etc.) as per the plan and constitution. Keep changes minimal and additive.
After completing these 3 tasks:

Show a clear summary of what was created/updated in each task.
Verify the folder structure and schema changes.
Rebuild and test that the basic setup still works (docker compose up -d --build api and health check).

End your response exactly with this line:
✅ T001 to T003 completed successfully. Foundation setup done for Phase 3. Ready for next 3 tasks.
Start now.

## Response snapshot

Executed three user-scoped tasks (note: these describe different work than the numeric
T001–T003 in tasks.md; they correspond to items in the tasks.md Foundation Hardening
sub-phase, specifically T006–T010 for the migrations).

**T001 (user) — Scaffolding**: created new Phase 3 top-level and sub-directories with
`.gitkeep` placeholders only. No code files written. Stray `.gitkeep` files in already-
populated parents (`deployments/k8s`, `tests/load`, `tests/e2e`, `web`) pruned. New
paths: `services/_shared/{logging,identity,otel}`, `services/dlq-handler/{src,tests}`,
`deployments/k8s/{base,overlays/{staging,prod},ingress,hpa,network-policies,secrets}`,
`observability/{prometheus/servicemonitors,grafana/{dashboards,provisioning},loki,tempo}`,
`tests/load/k6`, `tests/chaos/{scenarios,injectors,generator}`,
`tests/e2e/{gmail,whatsapp,webform,cross_channel}`, `.github/workflows`,
`docs/{architecture,artifacts}`.

**T002 (user) — Database init**: updated `database/schema.sql` header to reflect the
split between Phase 2 baseline and Phase 3 migrations (no schema body changed).
Rewrote `database/README.md` with Phase 3 migration table, apply instructions
(Compose + K8s), and rollback notes. `migrations/` directory was already present with
alembic config.

**T003 (user) — Foundational migrations**: wrote five up/down SQL pairs per plan's
M1 deliverables (constitution §V + §VII):
- `002_processed_messages` (idempotency; message_id UUID PK, 30-day TTL index).
- `003_gmail_checkpoints` (per-mailbox historyId).
- `004_secret_rotation_log` (append-only; BEFORE UPDATE/DELETE trigger raises).
- `005_pii_access_log` (append-only; same trigger pattern).
- `006_customer_identity_resolution` (rules table + append-only decisions audit with
  encrypted BYTEA fields for candidate email/phone).

Marked tasks.md T006–T010 as [X] (the migrations); left the wider foundation tasks
T001–T005, T011–T015 open as they involve CI/coverage verification, backfill,
ESO install, and docs still to be completed.

**Verification**:
- `docker compose up -d --build api` — image rebuilt, container up.
- `curl http://localhost:8000/health` → **HTTP 200** in 0.21s, body
  `{"status":"ok","app_name":"CRM Digital FTE Factory API","version":"0.1.0",...}`.
- Migration SQL files are syntactically sane; Testcontainers round-trip verification
  is deferred to sub-phase 2 where the CI harness lands.

**Note for the user**: Docker Desktop was not running at the start of the verification
step; paused and asked before retrying. User chose "wait while I start Docker Desktop";
verification succeeded on the retry.

## Outcome

- ✅ Impact: Phase 3 repo layout now matches the plan's project structure; database
  idempotency, checkpointing, and audit infrastructure are in place as reversible SQL.
  Nothing user-facing has changed; api `/health` still green.
- 🧪 Tests: api rebuild + health check pass. SQL files not executed against Postgres
  in this run (deferred).
- 📁 Files: 2 updated (schema.sql header, database/README.md), 10 migrations created
  (5 up + 5 down), ~35 .gitkeep placeholders, 5 entries ticked in tasks.md.
- 🔁 Next prompts: user prompt will be the next batch of three tasks (most likely
  T004/T005 ADRs and T011 backfill, or jumping to Stream B platform work).
- 🧠 Reflection: the user's numbered T001/T002/T003 in the prompt do NOT map to the
  tasks.md numbers — they describe a scope of "structure + schema + migrations".
  Flagged by marking tasks.md T006–T010 rather than faking T001–T003 completion.

## Evaluation notes (flywheel)

- Failure modes observed: Docker daemon was offline at the moment of first `docker
  info` check — flagged via AskUserQuestion rather than silently skipping.
- Graders run and results (PASS/FAIL): PASS (health check 200, all new migration files
  present and readable, no Phase 2 file was deleted, folder additions are purely
  additive per Constitution §Structural Rules).
- Prompt variant (if applicable): n/a
- Next experiment (smallest change to try): add a lightweight `make migrate-up` /
  `make migrate-down` target in the repo root that applies Phase 3 migrations over an
  existing Phase 2 baseline — would make ad-hoc local verification one command.
