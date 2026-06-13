---
id: 054
title: Phase 4 live smoke and deploy hardening
stage: general
date: 2026-06-07
surface: agent
model: claude-opus-4-8[1m]
feature: none
branch: save/local-redis-batch-2026-06-02
user: YASIR272
command: (conversational — Phase 4 continuation)
labels: ["phase4","staging","e2e-smoke","kind","deploy","observability"]
links:
  spec: null
  ticket: null
  adr: null
  pr: null
files:
 - phase4/staging/deploy.sh
 - phase4/testing/e2e-smoke.sh
 - phase4/testing/e2e-smoke.md
 - phase4/testing/results/smoke-incluster-20260608T005642Z.log
 - phase4/docs/status/session-2026-06-07.md
tests:
 - Live E2E smoke against in-cluster api (10.244.0.6:8000): 5 pass / 0 fail / 2 warn
 - bash -n deploy.sh — clean
 - bash -n e2e-smoke.sh — clean
---

## Prompt

You are the Technical Lead.

Continue from the Phase 4 scaffolding we did yesterday (phase4/ folder with deploy.sh, rollback.sh, e2e-smoke.sh, kickoff checklist aur roadmap).

**Next Actions:**

1. Quick status check of current local Kind cluster + what is ready.
2. Improve deploy.sh further if needed (especially offline mode + validation).
3. Run or simulate e2e-smoke.sh against local Kind.
4. Give updated Phase 4 execution plan with clear next 5 steps (including who does what).

Be practical and execution-focused. Start now.

## Response snapshot

1. **Status:** `kind-crm-phase3` recovered inside the node container (apiserver +
   api/postgres/redis Ready) after a Docker Desktop restart, but host kubectl is
   broken — the Docker port-proxy for 127.0.0.1:60715 did not rebind and `kind`
   CLI is not installed. Diagnosed via `docker exec`/`crictl`; apiserver `/livez`
   returns `ok` internally.
2. **deploy.sh hardened:** added `--verify-only` mode, extracted `run_verify()`
   with trap-based port-forward cleanup, fixed `kubectl diff` exit-code branching
   (0=no diff / 1=diff / >1=real error). `bash -n` clean.
3. **Smoke run (live):** executed against the real API via
   `docker exec node → curl <api-pod-ip>:8000` (kubectl tunnel down).
   Result **5 pass / 0 fail / 2 warn = GREEN**. Surfaced real contracts and
   corrected e2e-smoke.sh/.md: no `GET /` (use `/health`); `/metrics` 404 on the
   stale deployed image (predates commit 81933df); customer email needs routable
   TLD (`.test`→422); webform needs CSRF double-submit + reCAPTCHA (staging dummy
   key → 202 unreachable, asserted CSRF passes 403→400).
4. **Plan:** wrote `phase4/docs/status/session-2026-06-07.md` with next 5 steps +
   owners: (1) rebuild api for /metrics — Backend+DevOps; (2) install kind / fix
   host kubectl — DevOps; (3) decide staging reCAPTCHA — Backend; (4) stand up
   real crm-staging = roadmap Day 1 — DevOps; (5) Kafka spike on staging = Day 2 —
   Backend.

## Outcome

- ✅ Impact: First live, contract-accurate E2E smoke pass on Kind; deploy.sh gained a re-checkable health mode; roadmap accuracy corrected (/metrics not actually deployed).
- 🧪 Tests: Live smoke 5/0/2 green (saved to results/); both scripts pass `bash -n`.
- 📁 Files: deploy.sh, e2e-smoke.sh, e2e-smoke.md, results log, session-2026-06-07.md.
- 🔁 Next prompts: rebuild+redeploy api image; install kind; decide staging reCAPTCHA policy.
- 🧠 Reflection: Running against the *live* API (even via a docker-exec workaround) caught four contract mismatches that offline rendering never would.

## Evaluation notes (flywheel)

- Failure modes observed: Git Bash path translation broke `docker cp` and heredoc-to-`docker exec`; solved with base64-over-stdin and `MSYS_NO_PATHCONV=1`.
- Graders run and results (PASS/FAIL): live smoke PASS (5/0, 2 expected warns); syntax checks PASS.
- Prompt variant (if applicable): n/a
- Next experiment (smallest change to try): redeploy a fresh api image and re-run smoke to flip the /metrics WARN to PASS.
