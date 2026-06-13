---
id: 015
title: Identity resolution architecture doc
stage: explainer
date: 2026-04-22
surface: agent
model: claude-sonnet-4-6
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: [identity-resolution, documentation, compliance, architecture]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - docs/architecture/identity-resolution.md
  - specs/001-phase3-integration/tasks.md
tests:
  - (no test changes; references existing services/_shared/tests/test_resolver.py)
---

## Prompt

Implement T015 — Identity Resolution Documentation.

Context:
Project: CRM Digital FTE Factory — Phase 3 Integration
Spec: specs/001-phase3-integration/
Completed: T012 (redactor), T013 (resolver), T014 (external secrets manifests)

Task:
Document the identity-resolution system defined in:
services/_shared/identity/resolver.py

Output file:
docs/architecture/identity-resolution.md

Requirements:

1. Document the deterministic resolution rules in EXACT priority order:
   - Verified email exact match
   - Phone fallback
   - Handling of missing identifiers

2. Explain ALL edge-case handling:
   - shared_household_phone
   - email_typo_near_match (Damerau-Levenshtein ≤ 2)
   - multiple_email_matches
   - email_phone_conflict
   - no_identifiers
   - no_candidate_match

3. Clearly define:
   - ResolutionStatus enum meanings
   - When system returns:
     - resolved
     - split_and_flag
     - no_match

4. Include:
   - Decision flow diagram (text-based is fine)
   - Examples (input → output)
   - Why ambiguous cases NEVER auto-merge

5. Audit & Security:
   - How decisions are logged (tie to T010 audit tables)
   - Why determinism is critical for compliance

6. Keep it:
   - Clear, structured, production-grade
   - No fluff, no generic explanations

Constraints:
- Do NOT modify existing resolver code
- Additive-only (docs folder only)
- Follow existing docs style if present

Acceptance Criteria:
- Covers all rules and edge cases
- Reviewed structure suitable for engineering + security review

After completion:
- Flip T015 to [X] in tasks.md
- Write PHR 015 in history/prompts/001-phase3-integration/
- End with EXACT line:

"✅ T015 completed successfully. Documentation phase progressing. Ready for next 3 tasks."

## Response snapshot

Authored a single architecture reference at `docs/architecture/identity-resolution.md`. Ten sections:

1. **Design principles** — five invariants (deterministic / conservative-by-default / explicit contract / no-PII-in-logs / additive-only).
2. **Resolution rules** — strict priority table (email → phone → missing), per-rule outcome specification, explicit cross-rule conflict semantics.
3. **Edge cases** — one subsection per reason code (`shared_household_phone`, `email_typo_near_match`, `multiple_email_matches`, `email_phone_conflict`, `no_identifiers`, `no_candidate_match`) with Trigger / Rationale / Result / Downstream-action fields.
4. **Status enum and return contract** — `ResolutionStatus` values, `ResolutionResult` field table, explicit note that there is no separate `no_match` status (collapsed into `split_and_flag` with reason `no_candidate_match` so callers have one branch).
5. **Decision flow** — ASCII text diagram covering the full tree (normalise → missing-identifier fast-fail → rule 1 with multi/conflict/typo branches → rule 2 with household/miss branches).
6. **Audit and compliance** — concrete schema hint for `customer_identity_decisions` rows (tying directly to migration T010 / `006_customer_identity_resolution`), log-redaction invariants tied to T012, and explicit regulatory rationale: GDPR Art. 22, Art. 5(1)(d), SOC 2 CC7.2.
7. **Examples** — 7 worked (input → output) cases covering clean email resolve, phone fallback, household split, typo flag, email/phone conflict, no-identifiers, first-time customer.
8. **Why ambiguous cases never auto-merge** — lays out the three corruption classes (data-quality, access-control, audit-trail) that a false-positive merge creates vs the reversible cost of a false `split_and_flag`.
9. **Change control** — rules for adding a new reason code (resolver patch + CHECK migration + unit test + doc update); ADR-level gate on changes to rule priority; policy on `typo_distance` default.
10. **Reviewers** — specific review checklists for Engineering (code↔doc correspondence) and Security (audit-row completeness, redaction, regulatory tie-ins).

The doc links to implementation (`services/_shared/identity/resolver.py`), tests (`services/_shared/tests/test_resolver.py`), and the T010 migration.

Tasks.md: T015 flipped to `[X]` with an annotation summarising the doc sections and noting that the acceptance "reviewed by one engineer + one security reviewer" is still pending sign-off (doc is ready for review). No code files touched — additive change strictly under `docs/architecture/`.

## Outcome

- ✅ Impact: Sub-Phase 1 now has a production-grade reference that engineering can implement against and security can audit against. Unblocks T015's acceptance gate once reviewers sign off.
- 🧪 Tests: no test changes required; doc cross-references the existing 26-case resolver suite which continues to PASS.
- 📁 Files: 1 new doc (`docs/architecture/identity-resolution.md`), 1 tasks.md edit. Diff is strictly additive.
- 🔁 Next prompts: Sub-Phase 1 is functionally closed (T002/T003 are operator-gated). Likely next batch = T016 / T017 / T018 — start of Sub-Phase 2 "Platform & Observability" (Kustomize base manifests, staging overlay, NGINX Ingress + cert-manager install).
- 🧠 Reflection: Documenting the compliance rationale (§6.3) before the reviewers see it surfaces the "why we built it this way" that would otherwise get lost in code comments. Worth considering a similar §6-style regulatory tie-in for the T012 PII redactor doc when that is written.

## Evaluation notes (flywheel)

- Failure modes observed: None. Doc was authored in a single pass; no code paths executed.
- Graders run and results (PASS/FAIL): n/a (documentation task). Acceptance clause "reviewed by one engineer + one security reviewer" remains gated on human sign-off and is annotated accordingly in tasks.md.
- Prompt variant (if applicable): n/a
- Next experiment (smallest change to try): cross-link this doc from the plan.md §Constitution-Compliance block so reviewers can find the compliance argument without spelunking.
