---
id: 008
title: DLQ handler start keepalive loop
stage: refactor
date: 2026-04-21
surface: agent
model: claude-sonnet-4-6
feature: 001-phase3-integration
branch: main
user: YASIR272
command: manual
labels: ["phase3", "dlq-handler", "refactor", "async", "reliability"]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - services/dlq-handler/src/main.py
tests:
  - python -c "import ast; ast.parse(...)" — main.py parses cleanly
---

## Prompt

You are improving production reliability of an async service.

-------------------------------------

TASK:

Update services/dlq-handler/src/main.py

-------------------------------------

PROBLEM:

The DLQHandler.start() method does not keep the service alive.
It starts and exits immediately.

This will break:
- Kafka consumers (future tasks)
- Kubernetes pods (will restart)
- Long-running workers

-------------------------------------

REQUIREMENTS:

1. Modify start() to include a run loop:

- Keep service alive while self._running is True
- Use async loop (no blocking)
- Use small sleep (e.g. 1 second)

Example pattern:
while self._running:
    await asyncio.sleep(1)

2. Ensure:
- stop() cleanly exits the loop
- no busy-waiting
- CPU efficient

3. Do NOT add Kafka logic yet
4. Keep structure clean

-------------------------------------

OUTPUT:

Show ONLY updated start() method

## Response snapshot

Replaced the no-op idle section of `start()` with a `while self._running: await asyncio.sleep(1)` loop wrapped in `try/except asyncio.CancelledError/finally`. CancelledError is re-raised so task cancellation propagates correctly. Sleep yields to the event loop → zero CPU at idle; `stop()` flipping `_running` makes the next sleep-tick exit cleanly within ≤1s.

Side-effect fix: the blocking-start contract broke `_run()`, which previously assumed `start()` returned immediately. Wrapped `handler.start()` in `asyncio.create_task(...)` and awaited it after the signal-driven `handler.stop()` in the `finally`. Now `_run` waits on `stop_signal.wait()` while the keepalive loop runs concurrently, and `await run_task` in `finally` guarantees clean shutdown-ordering on SIGINT/SIGTERM.

Verified: `ast.parse` passes.

## Outcome

- ✅ Impact: DLQ pod will stay alive indefinitely in K8s; will not trigger CrashLoopBackOff; future Kafka consumer work (T039) now has a live loop to attach to.
- 🧪 Tests: ast.parse PASS. No runtime test yet (deferred to T039 integration tests).
- 📁 Files: 1 modified (main.py — `start()` body + `_run()` task wrapping).
- 🔁 Next prompts: likely Dockerfile + K8s manifests for DLQ handler, or next 3-task batch.
- 🧠 Reflection: changing `start()` from non-blocking to blocking cascaded into `_run()` — always check call-sites when flipping a coroutine's contract.

## Evaluation notes (flywheel)

- Failure modes observed: initial skeleton's "just log and return" start() would have caused pod restart loops in prod. Caught by user's reliability-review pass.
- Graders run and results (PASS/FAIL): ast.parse PASS; reliability requirement checklist PASS.
- Prompt variant (if applicable): n/a.
- Next experiment (smallest change to try): none.
