---
id: 055
title: Batch 1+2 — Implement All Buildable Pending Tasks
stage: green
date: 2026-05-31
surface: agent
model: claude-opus-4-8[1m]
feature: 001-phase3-integration
branch: main
user: YASIR272
command: (none)
labels: ["phase3", "24h-gate", "batch-implementation", "docs", "kustomize", "chaos"]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - tests/chaos/scenarios/24h_plan.yaml
  - tests/chaos/scenarios/run_plan.py
  - tests/chaos/scenarios/README.md
  - deployments/k8s/overlays/staging-24h/namespace.yaml
  - deployments/k8s/overlays/staging-24h/kustomization.yaml
  - deployments/k8s/overlays/staging-24h/bootstrap-job.yaml
  - deployments/k8s/overlays/staging-24h/bootstrap-script-configmap.yaml
  - tests/chaos/generator/profiles/24h.yaml
  - tests/chaos/generator/traffic_gen.py
  - docs/24h-preflight-checklist.md
  - docs/24h-oncall-schedule.md
  - docs/24h-spotcheck.md
  - docs/chaos-test-report.md
  - docs/oncall-playbook.md
  - docs/phase3-dod.md
  - README.md
  - specs/001-phase3-integration/tasks.md
tests:
  - "run_plan.py --validate → VALID exit 0"
  - "run_plan.py --dry-run --speedup 5760 → 4 events fire in order, exit 0"
  - "kubectl kustomize overlays/staging-24h → exit 0, all projected into staging-24h"
  - "traffic_gen profile load asserts duration/rate/spike/mix/MC all PASS"
---

## Prompt

[Batch 1: T084/T085/T086. Batch 2: T083, T087, T089, T090, T098+T100, T067 doc, README honest status.
Build all locally-buildable pending tasks before live operational work. Mark [X] only with real
on-disk evidence; keep [ ] where acceptance needs a live run. After each batch, report count +
newly-done + remaining + ask for confirmation. Chosen policy: build artifact but keep [ ] for tasks
whose acceptance requires a live dry-run/post-gate evidence; flip only pure-doc tasks.]

## Response

**Count: 76/100 → 80/100 (20 pending).**

**Batch 1 (3 artifacts, kept `[ ]` — live-run acceptance):**
- T086: `tests/chaos/scenarios/24h_plan.yaml` (continuous pod-kill+API-throttle, rolling restart
  T+12h, secret rotation T+18h) + `run_plan.py` (stdlib+PyYAML validator/runner: validates structure,
  Go-style durations, horizon bound, injector-exists-on-disk; scaled dry-run; live gated by --enable)
  + README. Verified: --validate exit 0, dry-run fires all 4 in order, live refused without --enable.
  Fixed Windows cp1252 via stdout.reconfigure(utf-8).
- T084: `overlays/staging-24h/` (namespace + kustomization + bootstrap Job + ConfigMap that migrates
  empty DB + creates fresh Kafka topics incl. 4 .dlq). Verified: `kubectl kustomize` exit 0.
- T085: `generator/profiles/24h.yaml` + backward-compatible `--profile` flag on traffic_gen.py.
  Verified: all values assert (1440/100/500/120, mix 40/35/25 sum 1.0, MC 0.20); --enable gate intact.

**Batch 2 (docs):**
- Flipped `[X]`: T083 (`docs/24h-preflight-checklist.md`, 7 STOP/WARN sections), T087
  (`docs/24h-oncall-schedule.md`, 6×4h grid + handoff checklist referencing runbook), T098 (DoD
  checklist ticked in phase3-dod.md, build+live columns), T100 (Constitution 7/7 re-check table).
- Authored, kept `[ ]`: T089 (`docs/24h-spotcheck.md`, 50-interaction post-run checklist), T090
  (scorecard-production subsection wiring chaos-test-report.md to scorecard.py).
- T067 doc half: added "Trace Lookup Procedure (T067)" to oncall-playbook.md (+ToC); live test still gated.
- README + phase3-dod.md status corrected from "85/85 / IMPLEMENTATION COMPLETE" to honest
  "80/100 build complete, operational gate pending". tasks.md reconciliation banner updated to 80/100.

**Remaining 20 (all operational/execution):** T002, T003, T018, T030, T052, T054, T064, T065, T066,
T067 (live), T079-T081 (rehearsals), T084-T086+T088-T090 (24h gate run), T099 (tag at gate commit).

**Next step proposed:** local Kind cluster deployment test (apply staging overlay; begin converting
T018/T030 operational checkboxes to real evidence), pending user confirmation.
