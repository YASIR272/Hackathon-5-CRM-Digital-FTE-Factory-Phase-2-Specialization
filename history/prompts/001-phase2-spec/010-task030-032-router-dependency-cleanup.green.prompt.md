---
id: 10
title: Task 030-032 Router Export and Dependency Cleanup
stage: green
date: 2026-04-09
surface: agent
model: claude-sonnet-4-6
feature: 001-phase2-spec
branch: 001-phase2-spec
user: YASIR272
command: task-bundle
labels: ["routers", "dependencies", "cleanup", "imports"]
links:
  spec: specs/001-phase2-spec/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - services/api/routers/__init__.py
  - services/api/main.py
  - services/api/dependencies.py
tests:
  - none
---

## Prompt

TASK-030 + TASK-031 + TASK-032 (3-Task Bundle)
You are doing strictly only TASK-030, TASK-031, and TASK-032. Nothing else.
TASK-030: Create file: services/api/routers/__init__.py (ensure it properly exports all routers: health_router, customers_router, tickets_router).
TASK-031: Update services/api/main.py to use the clean import from routers.__init__ (remove any direct imports if still present).
TASK-032: Create file: services/api/dependencies.py (update if needed) to provide a proper get_db dependency using SQLAlchemy session (minimal version only).
Strict Rules: Only work inside services/api/ folder. Keep all changes minimal. Do NOT add any real database queries, CRUD operations, or business logic.

## Response snapshot

- TASK-030: Fixed routers/__init__.py imports from absolute (from routers.X) to relative (from .X) for proper package resolution. Exports health_router, customers_router, tickets_router.
- TASK-031: main.py already uses clean import from routers package. No changes needed.
- TASK-032: dependencies.py already provides minimal get_db dependency using SQLAlchemy session. No changes needed.

## Outcome

- ✅ Impact: Router package uses proper relative imports; main.py and dependencies.py confirmed clean
- 🧪 Tests: No tests added (minimal cleanup tasks)
- 📁 Files: 1 file modified (routers/__init__.py), 2 files verified unchanged
- 🔁 Next prompts: TASK-033
- 🧠 Reflection: Most files were already correct from prior tasks; only relative import fix was needed

## Evaluation notes (flywheel)

- Failure modes observed: None
- Graders run and results (PASS/FAIL): N/A
- Prompt variant (if applicable): 3-task bundle
- Next experiment (smallest change to try): N/A
