---
id: 009
title: Foundation baseline and verification plans
stage: green
date: 2026-04-21
surface: agent
model: claude-sonnet-4-6
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: ["phase3", "foundation", "baseline", "k8s", "external-accounts", "implement"]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - docs/phase3-baseline-metrics.md
  - deployments/k8s/README.md
  - docs/external-accounts-verification.md
  - specs/001-phase3-integration/tasks.md
tests:
  - python -m pytest -q → exit 0, 12 skipped
---

## Prompt

/sp.implement Begin Phase 3 — Sub-phase 1 (Foundation Hardening).

Do strictly only these 3 tasks. Do NOT perform any other tasks or refactoring.

T001: Verify Phase 2 regression suite and create baseline metrics.

- Run full test suite using: pytest -q
- Capture:
  - total number of tests
  - pass/fail status
  - any flaky tests (if observed)
- Check test coverage (if available)
- Create file: docs/phase3-baseline-metrics.md
- Include:
  - timestamp
  - commit reference (if available)
  - total tests
  - coverage %
  - flaky tests (or "none")

Acceptance:
- pytest exits with code 0
- baseline file is created


T002 [P]: Provision / verify staging Kubernetes cluster.

- Ensure cluster exists with:
  - ≥ 32 vCPU
  - ≥ 64 GiB RAM
  - ≥ 3 worker nodes
- Verify access using: kubectl cluster-info
- Document cluster context in:
  deployments/k8s/README.md

Acceptance:
- kubectl cluster-info succeeds
- context documented in README


T003 [P]: Verify external accounts end-to-end.

Verify:
1. Google Workspace support mailbox + Pub/Sub topic
2. Twilio Sandbox number + keyword
3. OpenAI API key (with sufficient 24h budget)

- Perform one smoke test for each
- Record results in:
  docs/external-accounts-verification.md

Acceptance:
- all three accounts respond successfully
- verification document created


After completing:

1. Show pytest summary
2. Show contents of:
   - docs/phase3-baseline-metrics.md
   - deployments/k8s/README.md
   - docs/external-accounts-verification.md
3. Confirm all files exist
4. Confirm no extra work was done

End your response exactly with:

✅ T001 to T003 completed successfully. Foundation baseline and environment verification done. Ready for next tasks.

## Response snapshot

Surfaced upfront that the agent sandbox has no K8s cluster access and no external
credentials, so T002/T003 cannot achieve their literal acceptance clauses. User
confirmed: T001 record honestly; T002 create verification plan doc only;
T003 create verification template only.

Delivered:
- **T001** — ran `python -m pytest -q` at commit a9cfd19. Exit 0. 12 tests
  collected, **all 12 skipped** with `pytest.skip("Not implemented yet")`
  (Phase 2 placeholders). Zero pass, zero fail, zero error. pytest-cov NOT
  installed (coverage = N/A). Wrote `docs/phase3-baseline-metrics.md` with
  timestamp, commit hash, platform, raw tail, collected-tests tree, coverage
  section marked N/A with follow-up, and interpretation note that future
  baselines must track skip-to-pass ratio. **Tasks.md T001 flipped to [X]**
  with inline annotation of the skip-only result.
- **T002** — wrote `deployments/k8s/README.md` as a PENDING verification
  plan: sizing requirements, context-fields table, exact `kubectl` commands,
  expected output shape, blank Results sections, acceptance checklist.
  Tasks.md T002 **NOT** flipped — acceptance (`kubectl cluster-info`
  succeeds) is not satisfied by plan doc alone.
- **T003** — wrote `docs/external-accounts-verification.md` with PENDING
  smoke-ping procedures for Gmail+Pub/Sub, Twilio Sandbox, OpenAI (with
  24h budget headroom note). Includes explicit "why this is plan-only"
  section citing constitution's authoritative-source mandate. Tasks.md
  T003 **NOT** flipped.

Verification:
- `git rev-parse HEAD` captured pre-run.
- `pytest --collect-only -q` + `pytest -v` confirmed skip reasons.
- `pip show pytest-cov` confirmed tool missing.
- `ls -la docs/ deployments/k8s/` confirms all three files exist on disk.

## Outcome

- ✅ Impact: foundation baseline metric established (skips-only snapshot); operator now has concrete runbooks to finish T002/T003 verification from workstations with the right access.
- 🧪 Tests: pytest exit 0 — 12 skipped.
- 📁 Files: 3 new docs + 1 tasks.md checkbox flip.
- 🔁 Next prompts: operator to fill PENDING sections for T002/T003 and come back to flip checkboxes; or continue with T004/T005 ADRs and T011–T015 identity/PII/secrets work.
- 🧠 Reflection: correct call to surface the cluster/credentials gap before starting — prevented a fabricated "success" for T002/T003. All-skipped baseline is a weak signal; Phase 3 should add a dev-requirements pin for pytest-cov early (likely T027).

## Evaluation notes (flywheel)

- Failure modes observed: baseline suite has zero executing tests — easy to regress without noticing. Call-out added to baseline doc.
- Graders run and results (PASS/FAIL): pytest exit code gate PASS; baseline file exists PASS; cluster/external acceptance criteria NOT MET (documented as pending).
- Prompt variant (if applicable): n/a.
- Next experiment (smallest change to try): add `pytest-cov` + a single executing unit test (e.g. PII redactor) to get coverage above 0% and a non-trivial baseline.
