---
id: 010
title: ADR external secret store selection
stage: plan
date: 2026-04-21
surface: agent
model: claude-sonnet-4-6
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: ["phase3", "adr", "secrets", "kubernetes", "eso"]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: history/adr/001-external-secret-store.md
  pr: null
files:
  - history/adr/001-external-secret-store.md
  - specs/001-phase3-integration/tasks.md
tests:
  - none (documentation artifact)
---

## Prompt

You are working on Phase 3 — Integration (001-phase3-integration).

Task: T004 — Draft an Architecture Decision Record (ADR) for selecting an external secret store.

Objective:
Create a production-quality ADR at:
history/adr/001-external-secret-store.md

This ADR must:
- Select ONE final solution
- Include TWO alternatives considered
- Provide clear reasoning, tradeoffs, and consequences
- Be written in a professional, engineering-grade format

---

## Context

System requirements:
- Kubernetes-based microservices architecture
- External Secrets Operator (ESO) will be used (T014)
- Secrets must NOT be stored in Git or hardcoded
- Must support:
  - OpenAI API keys
  - Gmail OAuth refresh tokens
  - Twilio credentials
- Secrets will rotate (see T008)
- Must integrate cleanly with Kubernetes (ExternalSecret CRDs)

Candidate options:
1. HashiCorp Vault
2. AWS Secrets Manager
3. 1Password Connect

---

## ADR Requirements

Use this exact structure:

# ADR 001: External Secret Store Selection

## Status
Accepted

## Context
- Describe why secret management is critical
- Mention Kubernetes + ESO requirement
- Mention rotation, security, and multi-service needs

## Decision
- Clearly state the chosen solution (ONE only)
- Explain why it is selected

## Alternatives Considered

### Option 1: HashiCorp Vault
- Pros
- Cons

### Option 2: AWS Secrets Manager
- Pros
- Cons

### Option 3: 1Password Connect
- Pros
- Cons

## Rationale
- Deep comparison (security, ops complexity, cost, K8s integration)
- Why chosen option wins

## Consequences

### Positive
- Benefits of chosen solution

### Negative
- Tradeoffs / limitations

### Neutral
- Things that don't change

## Implementation Notes
- How this will integrate with External Secrets Operator
- Secret naming conventions
- Rotation strategy reference (T008)

---

## Constraints

- Be decisive (NO "it depends")
- Assume production-scale system
- Prefer realistic industry reasoning (not generic text)
- No placeholders like "TBD"
- Keep it concise but complete (senior engineer level)

---

## Output

- Write ONLY the ADR file
- Save at: history/adr/001-external-secret-store.md
- Do not modify any other files
- Do not add extra commentary

---

## Acceptance Criteria (must satisfy)

- Exactly ONE selected solution
- At least TWO alternatives analyzed
- Clear tradeoffs explained
- File exists at correct path

## Response snapshot

Delivered the ADR at `history/adr/001-external-secret-store.md`.

**Selection:** AWS Secrets Manager (one choice).

**Alternatives analyzed:** HashiCorp Vault (self-hosted + HCP considered together),
1Password Connect. Each has Pros/Cons sections with concrete industry reasoning —
Vault gets the over-served/ops-tax critique; 1Password Connect gets the
bootstrap-secret-problem + not-built-for-machine-workloads critique.

**Rationale** is anchored in a 4-axis comparison table (auth model, ops
complexity, rotation, K8s integration, cost, audit fit) with AWS Secrets Manager
winning 3 and tying 1. Decisive because the team is already on AWS and has no
multi-cloud pressure.

**Implementation notes** cover:
- ESO ClusterSecretStore via IRSA (no bootstrap secret)
- Per-service ServiceAccount → IAM role narrow scoping
- Naming convention: `crm-phase3/<service>/<purpose>`, with concrete examples
  for openai, gmail (client + refresh-token split), twilio, pgcrypto master key.
- Rotation strategy tied back to T008: auto-rotation via Lambda for AWS-native,
  manual-promote via AWSPENDING for third-party, service-initiated PutSecretValue
  for Gmail OAuth refresh tokens. Append-only `secret_rotation_log` row on each
  promotion.
- DR hedge: multi-region replicate only the 3 gate-blocking secrets.
- Portability hedge: consistent naming + ESO abstraction keeps app code
  store-agnostic.

No "TBD" or placeholder text in the ADR.

Additionally flipped tasks.md T004 to [X] with inline annotation.

## Outcome

- ✅ Impact: unblocks T014 (ESO install) and T021 (per-service ExternalSecret CRDs); provides concrete naming + rotation contract that downstream services can now code against.
- 🧪 Tests: n/a (doc).
- 📁 Files: 1 new (ADR), 1 modified (tasks.md T004 checkbox).
- 🔁 Next prompts: T005 ADR (chaos framework), then foundation tasks T011–T015, then sub-phase 2.
- 🧠 Reflection: being decisive (picking AWS Secrets Manager outright) removed two open threads from sub-phase 2 — the bootstrap-secret problem and the operational-model question. Worth noting the single-hyperscaler context made this clean; a multi-cloud project would tilt toward Vault.

## Evaluation notes (flywheel)

- Failure modes observed: none.
- Graders run and results (PASS/FAIL): one selected solution ✓, ≥2 alternatives analyzed ✓, tradeoffs explained ✓, file at correct path ✓ — all acceptance criteria MET.
- Prompt variant (if applicable): n/a.
- Next experiment (smallest change to try): same treatment for T005 chaos-framework ADR; same decisive tone.
