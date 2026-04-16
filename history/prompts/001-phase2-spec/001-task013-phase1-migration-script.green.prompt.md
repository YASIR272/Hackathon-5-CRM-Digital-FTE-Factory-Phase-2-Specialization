---
id: 001
title: TASK-013 Phase 1 Data Migration Script
stage: green
date: 2026-04-08
surface: agent
model: claude-sonnet-4-6
feature: 001-phase2-spec
branch: 001-phase2-spec
user: YASIR272
command: TASK-013
labels: ["migration", "database", "phase1-to-phase2", "python"]
links:
  spec: specs/001-phase2-spec/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - database/migrations/migrate_phase1_data.py
tests:
  - none
---

## Prompt

TASK-013 ONLY
You are doing strictly only TASK-013. Nothing else.
Rules (follow 100%):

Create only one file: database/migrations/migrate_phase1_data.py
This should be a Python script that migrates data from Phase 1 (JSON files) to Phase 2 PostgreSQL database.
Script should:
Accept --phase1-dir argument and --dry-run option
Be idempotent (safe to run multiple times)
Connect to PostgreSQL using environment variables
Migrate customers, tickets, interactions, and memory data
Print clear summary at the end

Keep the script simple and clean. Do NOT add complex features.

After finishing:
Show:

Full content of the script (or first 30 lines + last 20 lines if too long).
Confirmation: "Only migrate_phase1_data.py created for Phase 1 data migration. No other changes."

End your response exactly with this line:
✅ TASK-013 completed successfully. Phase 1 data migration script created minimally and ready for TASK-014.
Start now.

## Response snapshot

Created `database/migrations/migrate_phase1_data.py` (227 lines). Python script that:
- Accepts `--phase1-dir` (required) and `--dry-run` (optional) arguments
- Connects to PostgreSQL via env vars (POSTGRES_HOST, POSTGRES_PORT, POSTGRES_DB, POSTGRES_USER, POSTGRES_PASSWORD)
- Loads 4 JSON files: customers.json, tickets.json, interactions.json, customer_memory.json
- Inserts into 4 tables with ON CONFLICT DO NOTHING for idempotency
- Prints record counts found and inserted as summary
- Rolls back on error, commits on success

## Outcome

- ✅ Impact: Phase 1 data migration capability added; enables data continuity from prototype to production
- 🧪 Tests: none (script not executed; requires live PostgreSQL)
- 📁 Files: 1 file created (database/migrations/migrate_phase1_data.py)
- 🔁 Next prompts: TASK-014
- 🧠 Reflection: Clean, minimal script aligned to schema.sql columns. Idempotent via ON CONFLICT on unique keys.

## Evaluation notes (flywheel)

- Failure modes observed: none
- Graders run and results (PASS/FAIL): N/A
- Prompt variant (if applicable): N/A
- Next experiment (smallest change to try): N/A
