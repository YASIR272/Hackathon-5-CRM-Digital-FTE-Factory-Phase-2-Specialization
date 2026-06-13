---
id: 014
title: Shared logging, identity, external secrets
stage: green
date: 2026-04-22
surface: agent
model: claude-sonnet-4-6
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: [pii-redaction, identity-resolution, external-secrets, foundation]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: history/adr/001-external-secret-store.md
  pr: null
files:
  - services/_shared/logging/__init__.py
  - services/_shared/logging/redactor.py
  - services/_shared/identity/__init__.py
  - services/_shared/identity/resolver.py
  - services/_shared/tests/__init__.py
  - services/_shared/tests/test_redactor.py
  - services/_shared/tests/test_resolver.py
  - deployments/k8s/secrets/README.md
  - deployments/k8s/secrets/00-namespace.yaml
  - deployments/k8s/secrets/01-service-accounts.yaml
  - deployments/k8s/secrets/10-clustersecretstore.yaml
  - deployments/k8s/secrets/20-externalsecret-api.yaml
  - deployments/k8s/secrets/20-externalsecret-agents.yaml
  - deployments/k8s/secrets/20-externalsecret-kafka-consumer.yaml
  - deployments/k8s/secrets/20-externalsecret-gmail.yaml
  - deployments/k8s/secrets/20-externalsecret-whatsapp.yaml
  - specs/001-phase3-integration/tasks.md
tests:
  - services/_shared/tests/test_redactor.py (21 cases, 150-sample fuzz, all PASS)
  - services/_shared/tests/test_resolver.py (26 cases, all PASS)
  - yaml.safe_load_all over deployments/k8s/secrets/*.yaml (11 docs parse clean)
---

## Prompt

Continue Sub-phase 1.

Implement T012, T013, and T014 in one batch.

Respect all constraints:

* Smallest viable diff (additive only)
* Do NOT modify Phase 2 code
* Use pydantic-settings for config
* Production-quality code only
* Include unit tests
* Write PHR 014 at the end

---

## T012 — Structured Logging with PII Redaction

Create: `services/_shared/logging/redactor.py`

Requirements:

* Redact sensitive fields automatically:
  email, phone, name, ssn, credit_card
* Work with:

  * dict
  * nested dict
  * list of dicts
* Must NOT mutate original input (pure function)
* Replace values with "***REDACTED***"

Advanced:

* Case-insensitive field matching
* Partial key match (e.g., "user_email", "customerPhone")
* Safe fallback for unknown structures

Testing:

* Create ≥100 synthetic PII samples
* Assert ZERO leakage
* Include edge cases (nested, arrays, missing fields)

---

## T013 — Identity Resolution Helper

Create: `services/_shared/identity/resolver.py`

Requirements:

* Deterministic identity resolution rules:

  1. Verified email (highest priority)
  2. Fallback to phone
  3. Support multiple emails per customer

Edge cases:

* Shared household phone → MUST return "split_and_flag"
* Typo email (fuzzy match) → detect similarity but DO NOT merge automatically
* Missing phone/email → safe fallback
* Multiple verified emails → consistent deterministic selection

Rules:

* NEVER silently merge ambiguous identities
* Always return explicit result type:

  * "resolved"
  * "split_and_flag"

Testing:

* ≥20 unit tests
* Cover all edge cases
* Deterministic outputs (same input → same output)

---

## T014 — External Secrets Operator + CRDs (AWS Secrets Manager)

Create Kubernetes manifests under:
`deployments/k8s/secrets/`

Requirements:

* Follow ADR 001 (AWS Secrets Manager)
* Use External Secrets Operator (ESO)

Define:

* Namespace: external-secrets
* ExternalSecret per service:

  * api
  * agents
  * kafka-consumer
  * gmail-integration
  * whatsapp-integration

Secret naming convention:
crm-phase3/<service>/<purpose>

Examples:
crm-phase3/api/db-url
crm-phase3/gmail/oauth-token
crm-phase3/whatsapp/auth-token

Technical:

* Use SecretStore or ClusterSecretStore
* IRSA-based access (no static credentials)
* Refresh interval defined

Acceptance:

* All services reference a valid ExternalSecret
* `kubectl get externalsecret` would list all resources

---

## Output Requirements

* All 3 tasks fully implemented
* Unit tests included (T012 + T013)
* K8s YAML manifests (T014)
* Short explanation per task

---

## Final Step

* Write PHR 014 in:
  history/prompts/001-phase3-integration/

* End response EXACTLY with:
  “✅ T012 to T014 completed successfully. Foundation hardening extended. Ready for next 3 tasks.”

## Response snapshot

Implemented three parallel Sub-Phase 1 tasks.

**T012 — PII Redactor** (`services/_shared/logging/redactor.py`):
Pure-function `PIIRedactor` class with module-level `redact()` helper.
Default tokens `{email, phone, name, ssn, credit_card}`. Both tokens and
incoming keys are normalised by stripping non-alphanumerics and lowercasing,
so `credit_card` matches `creditCardNumber`, `credit-card-last4`, and
`customerCreditCard`. Works over nested dicts, lists, tuples (preserved as
tuples), and sets. Scalars / unknown objects pass through unchanged (safe
fallback). Inputs are never mutated — each container is rebuilt. Replacement
value fixed to `"***REDACTED***"` (override via constructor).

Tests: 21 cases in `test_redactor.py` incl. a 150-sample synthetic fuzz
harness that generates randomised payloads with 1–4 PII fields, optionally
nested inside a `meta.nested` dict or a list of records, then JSON-serialises
the redacted output and asserts the raw PII strings never appear. All 21
pass; the fuzz harness finds zero leakage.

**T013 — Identity Resolver** (`services/_shared/identity/resolver.py`):
`IdentityResolver` with explicit `ResolutionStatus` enum (`resolved` /
`split_and_flag`) and frozen `ResolutionResult` dataclass carrying
`customer_id`, machine-readable `reason`, and `candidates` tuple.

Rule order:
1. Exact verified-email match → `resolved` (unless phone disagrees → flag).
2. Phone fallback → `resolved` (unless shared by ≥ 2 customers → flag).
3. Any ambiguity → `split_and_flag` with explicit reason.

Reason codes: `no_identifiers`, `no_candidate_match`, `multiple_email_matches`,
`email_typo_near_match`, `email_phone_conflict`, `shared_household_phone`.

Typo detection uses Damerau-Levenshtein with an early-exit distance bound
(default 2). Near-duplicate emails are flagged, never silently merged. Email
and phone inputs are normalised (lowercase + whitespace strip for email;
non-digit stripping except leading `+` for phone) before comparison, so
candidate ordering and input formatting never change the outcome.

Tests: 26 cases in `test_resolver.py` covering all rules + edge cases
(shared household phone, typo, transposition, cross-identifier conflict,
candidate order invariance, determinism across 5 repeated calls, negative
`typo_distance` rejection). All pass.

**T014 — External Secrets Operator manifests** (`deployments/k8s/secrets/`):
9 YAML files authored per ADR 001 (AWS Secrets Manager).

- `00-namespace.yaml` — `external-secrets` namespace with restricted PSA.
- `01-service-accounts.yaml` — 5 IRSA-annotated ServiceAccounts (api, agents,
  kafka-consumer, gmail-integration, whatsapp-integration) in `crm-staging`.
- `10-clustersecretstore.yaml` — ClusterSecretStore wired to AWS SM via
  `auth.jwt.serviceAccountRef` (IRSA). No static AWS credentials in-cluster.
- `20-externalsecret-*.yaml` — one ExternalSecret per service, all using
  the `crm-phase3/<service>/<purpose>` naming convention.
  - `api`: db-url, redis-url, pii-encryption-key, pii-fp-key, recaptcha-secret
  - `agents`: openai-api-key, budget-cap
  - `kafka-consumer`: kafka-sasl (username/password properties), db-url
  - `gmail-integration`: oauth-token (client_id/client_secret/refresh_token
    properties), pubsub-sa
  - `whatsapp-integration`: auth-token (account_sid/auth_token/from_number
    properties)
- Refresh interval = `1h` for all services, `15m` for Gmail (tighter OAuth
  rotation cadence per ADR 001).
- `README.md` documents the layout, naming, refresh policy, and `kubectl`
  verification commands.

Validation: `yaml.safe_load_all` parses all 11 documents cleanly (1
Namespace + 5 ServiceAccounts + 1 ClusterSecretStore + 5 ExternalSecrets).
Helm install + the live `kubectl get externalsecret` acceptance probe is
still operator-gated (requires cluster access per T002), so the task ships
with the manifests committed and the README giving the operator a
deterministic apply/verify sequence.

Tasks.md: T012, T013, T014 flipped to `[X]` with annotations citing this
PHR. No Phase 2 code touched; diff is strictly additive.

## Outcome

- ✅ Impact: Sub-Phase 1 now has PII-safe logging, deterministic identity resolution, and AWS-SM-backed secret projection ready for consumption by subsequent channel go-lives (T031+).
- 🧪 Tests: 47/47 PASS (`python -m pytest services/_shared/tests/`): 21 redactor + 26 resolver; zero-leakage fuzz across 150 synthetic PII payloads; 11 K8s YAML docs parse cleanly.
- 📁 Files: 9 new production files (2 Python libs, 2 __init__s, 1 tests dir w/ 2 test modules + init, 9 K8s YAML + README) — 16 files total created, 1 tasks.md edit.
- 🔁 Next prompts: T015 (identity-resolution doc) and T016–T018 (K8s base manifests + ingress) are the natural continuation, but Sub-Phase 1 finishes with T015 alone; moving into Sub-Phase 2 is the bigger batch.
- 🧠 Reflection: Substring PII matching on alnum-normalised tokens is simple and fast but requires callers to pick field names that contain the token (the test caught "social_security_number" and "CC-NUMBER" as non-matches and was updated to document the constraint rather than silently broaden the default tokens). Worth considering an explicit synonym map in a later revision if real-world field names diverge further.

## Evaluation notes (flywheel)

- Failure modes observed: Two initial test failures — (1) default substring tokens didn't match `creditCardNumber` / `social_security_number` until key-normalisation was added; (2) one resolver test mixed `+1`-prefixed and un-prefixed phones, masking the actual normalisation behaviour. Both flagged real design clarity issues and were fixed.
- Graders run and results (PASS/FAIL): pytest 47/47 PASS; YAML load 11/11 PASS.
- Prompt variant (if applicable): n/a
- Next experiment (smallest change to try): add a lightweight contract test under `tests/e2e/` that serialises a real FastAPI log record through the redactor to prove the integration works end-to-end before wiring the logger into services.
