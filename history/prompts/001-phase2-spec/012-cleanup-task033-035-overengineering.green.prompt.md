---
id: 12
title: Cleanup Over-engineering from Task 033 to 035
stage: green
date: 2026-04-09
surface: agent
model: claude-sonnet-4-6
feature: 001-phase2-spec
branch: 001-phase2-spec
user: YASIR272
command: cleanup
labels: ["cleanup", "models", "schemas", "crud", "simplification"]
links:
  spec: specs/001-phase2-spec/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - services/api/models.py
  - services/api/schemas.py
  - services/api/crud.py
tests:
  - none
---

## Prompt

CLEANUP TASK — Fix Over-engineering from TASK-033 to 035. Restore models.py to simple Pydantic BaseModel (remove SQLAlchemy declarative_base). Simplify schemas.py to minimal Create/Response. Simplify crud.py to bare placeholder functions.

## Response snapshot

- models.py: Restored to simple Pydantic BaseModel classes (Customer, Ticket, Interaction) — removed all SQLAlchemy ORM code, relationships, declarative_base.
- schemas.py: Stripped to minimal CustomerCreate, CustomerResponse, TicketCreate, TicketResponse — removed timestamps, from_attributes, Interaction schemas.
- crud.py: Reduced to bare function signatures with TODO comments — removed SQLAlchemy Session imports, type hints.

## Outcome

- ✅ Impact: All three files restored to minimal, appropriate state for current project phase
- 🧪 Tests: No tests (cleanup only)
- 📁 Files: 3 files simplified (models.py, schemas.py, crud.py)
- 🔁 Next prompts: TASK-036
- 🧠 Reflection: SQLAlchemy ORM models were premature — tasks called for minimal placeholders, not full ORM setup

## Evaluation notes (flywheel)

- Failure modes observed: Over-engineering in TASK-034 (added full ORM when only declarative_base was asked)
- Graders run and results (PASS/FAIL): N/A
- Prompt variant (if applicable): cleanup
- Next experiment (smallest change to try): Stick strictly to task wording, do not add extras
