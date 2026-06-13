---
id: 011
title: ADR chaos injection framework
stage: plan
date: 2026-04-21
surface: agent
model: claude-sonnet-4-6
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: ["phase3", "adr", "chaos", "kubernetes", "gate"]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: history/adr/002-chaos-framework.md
  pr: null
files:
  - history/adr/002-chaos-framework.md
  - specs/001-phase3-integration/tasks.md
tests:
  - none (documentation artifact)
---

## Prompt

You are working on Phase 3 — Integration.

Task: T005 — Draft ADR for chaos injection framework.

Create file:
history/adr/002-chaos-framework.md

Select ONE:
- Chaos Mesh (recommended)
- Litmus

Requirements:
- Same ADR structure as previous
- Must include both options in Alternatives
- Be decisive (no "it depends")
- Focus on Kubernetes-native chaos testing

Acceptance:
- One selected
- Alternatives analyzed
- Tradeoffs explained

## Response snapshot

Delivered ADR at `history/adr/002-chaos-framework.md` mirroring ADR 001 structure.

**Selection:** Chaos Mesh (decisive, aligned with user recommendation).

**Alternatives analyzed:** Chaos Mesh (chosen, full Pros/Cons) and Litmus
(full Pros/Cons). Key Litmus critiques: thinner network/DNS fault palette,
effectively requires Argo Workflows for non-trivial runs, heavier ChaosCenter
footprint, and no team operational experience — all material for a 24h gate.

**Rationale** uses a 7-axis comparison table. Chaos Mesh wins 4 (palette,
authoring, no orchestration dep, team familiarity), ties none meaningfully,
and loses 2 (built-in probes, dashboard UX) — both axes where we already
have better alternatives (Grafana/Loki + gate script for probes; we don't
need click-ops).

**Implementation notes** cover:
- Staging-only install with PSA `privileged` scoped to `chaos-testing` namespace.
- Controller RoleBinding scoped to `crm-staging` + `chaos-testing` only;
  explicit denial of `observability`, `external-secrets`, `kube-system`.
- Repository layout under `tests/chaos/{pod,network,time,io,stress,gate}/`
  with 7 concrete example experiment filenames matching the Phase 3 gate
  script requirements.
- M6 gate-script integration: bash + kubectl driver, SLO asserts via
  Prometheus, correlation IDs as CR annotations joinable with Loki.
- Three safety brakes: `make chaos-pause-all`, `make chaos-wipe`,
  `make chaos-uninstall`, plus a final `kubectl scale --replicas=0` brake.
- Observability wiring to the existing Prometheus + Grafana + Loki stack.
- Portability hedge noting 1-to-1 mapping for pod/network chaos to Litmus
  if ever migrated.

Tasks.md T005 flipped to [X] with inline annotation.

## Outcome

- ✅ Impact: M6 (24h chaos gate) planning unblocked — concrete experiment catalog, namespace/RBAC scoping, and safety brakes all decided. Unblocks tasks in the chaos sub-phase.
- 🧪 Tests: n/a.
- 📁 Files: 1 new (ADR), 1 modified (tasks.md T005 checkbox).
- 🔁 Next prompts: likely foundation tasks T011–T015 (PII backfill, ESO install, redaction library, identity resolver, docs), or jump to sub-phase 2.
- 🧠 Reflection: consistency with ADR 001's decisive tone + 4-axis rationale table paid off — reviewer expectations are now set for this project's ADR format. Next ADR should keep the same skeleton.

## Evaluation notes (flywheel)

- Failure modes observed: none.
- Graders run and results (PASS/FAIL): one selected solution PASS; alternatives analyzed PASS; tradeoffs explained PASS; file at correct path PASS.
- Prompt variant (if applicable): n/a.
- Next experiment (smallest change to try): none.
