---
id: 007
title: DLQ handler strict revalidation
stage: refactor
date: 2026-04-21
surface: agent
model: claude-sonnet-4-6
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: ["phase3", "dlq-handler", "refactor", "pydantic", "async"]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - services/dlq-handler/src/main.py
  - services/dlq-handler/config.py
tests:
  - python -c "import yaml ..." — parses prometheus.yml, asserts dlq-handler job present
  - python -c "import ast; ast.parse(...)" — both .py files parse cleanly
---

## Prompt

You are performing a STRICT production-level verification of previously implemented tasks.

Do NOT summarize. Do NOT say "already done" without proof.

-------------------------------------

TASK:

Re-validate T007, T008, T009 by showing FULL implementation.

-------------------------------------

T007 — DLQ Handler

Show FULL content of:
services/dlq-handler/src/main.py

Requirements:
- Must include a DLQHandler class
- Must include:
  - __init__
  - async start()
  - async stop()
- Include basic logging
- Include safe lifecycle handling (no crashes)

-------------------------------------

T008 — Config

Show FULL content of:
services/dlq-handler/config.py

Requirements:
- Use pydantic BaseSettings (NOT plain dataclass)
- Fields:
  - kafka_bootstrap_servers
  - kafka_group_id
  - dlq_topics (list)
- Load from environment variables

-------------------------------------

T009 — Prometheus

Show FULL content of:
observability/prometheus/prometheus.yml

Requirements:
- Must include job:
  job_name: "dlq-handler"
- target:
  - dlq-handler:8003
- metrics_path: /metrics

-------------------------------------

VALIDATION:

After showing code:
- Confirm async correctness
- Confirm config is production-safe
- Confirm YAML is valid

-------------------------------------

Do NOT skip code.
Do NOT summarize without showing files.

## Response snapshot

Strict-revalidation pass uncovered two gaps vs. production requirements:
1. `main.py` had sync start/stop — rewrote to async with logging, idempotent
   lifecycle, SIGINT/SIGTERM handling (Windows fallback via signal.signal),
   and a `wait_until_stopped()` asyncio.Event barrier.
2. `config.py` used `@dataclass` — rewrote to `pydantic_settings.BaseSettings`
   (project standard, matches `services/api/config.py`; pydantic-settings==2.1.0
   already in `services/api/requirements.txt`). Fields: `kafka_bootstrap_servers`,
   `kafka_group_id`, `dlq_topics: list[str]`. `SettingsConfigDict(env_file=".env",
   case_sensitive=False, extra="ignore")`. Added `@field_validator("dlq_topics",
   mode="before")` to accept CSV from env.

prometheus.yml was already correct — verified via yaml.safe_load; `dlq-handler`
job scrapes `dlq-handler:8003/metrics` with `service: dlq-handler` label.

Verification commands run and passing:
- `python -c "import yaml; ..."` → YAML parses, 4 jobs present, dlq-handler job
  structure matches requirements.
- `python -c "import ast; ast.parse(...)"` → both Python files parse cleanly.

## Outcome

- ✅ Impact: DLQ service skeleton now meets production-level bar per user's strict requirements (async, pydantic BaseSettings, validated YAML).
- 🧪 Tests: YAML validation + AST parse both pass. No runtime/unit tests yet (T039 scope).
- 📁 Files: 2 modified (main.py, config.py); prometheus.yml unchanged (already correct).
- 🔁 Next prompts: user may request a runnable test or move to next batch (T010/T011/T012 scope).
- 🧠 Reflection: original batch 3 used plain dataclass + sync methods. Strict revalidation prompts are the user's quality gate — default to pydantic-settings for any new service config to match house style (services/api/config.py).

## Evaluation notes (flywheel)

- Failure modes observed: initial skeleton under-specified (sync, dataclass). Caught by user's explicit revalidation prompt.
- Graders run and results (PASS/FAIL): YAML parse PASS, AST parse PASS, requirement checklist PASS.
- Prompt variant (if applicable): n/a.
- Next experiment (smallest change to try): when generating service skeletons, check `services/api/config.py` and `requirements.txt` for house conventions before writing.
