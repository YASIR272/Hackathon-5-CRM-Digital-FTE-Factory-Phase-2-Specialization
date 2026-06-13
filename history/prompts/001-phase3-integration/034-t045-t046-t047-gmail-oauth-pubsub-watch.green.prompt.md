---
id: 034
title: T045 T046 T047 Gmail OAuth PubSub Watch
stage: green
date: 2026-04-28
surface: agent
model: claude-sonnet-4-6
feature: 001-phase3-integration
branch: main
user: YASIR272
command: /sp.implement
labels: [phase3, gmail-integration, oauth, pubsub, oidc, cronjob, T045, T046, T047]
links:
  spec: specs/001-phase3-integration/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - services/gmail-integration/src/__init__.py
  - services/gmail-integration/src/oauth.py
  - services/gmail-integration/src/pubsub_handler.py
  - services/gmail-integration/src/watch_renewer.py
  - services/gmail-integration/tests/__init__.py
  - services/gmail-integration/tests/test_oauth.py
  - services/gmail-integration/tests/test_pubsub_handler.py
  - services/gmail-integration/tests/test_watch_renewer.py
  - deployments/k8s/base/gmail-integration/cronjob.yaml
  - deployments/k8s/base/gmail-integration/kustomization.yaml
  - specs/001-phase3-integration/tasks.md
tests:
  - services/gmail-integration/tests/test_oauth.py → 11 passed in 0.43s
  - services/gmail-integration/tests/ (combined) → 28 passed in 5.02s
  - yaml.safe_load_all PASS on cronjob.yaml + kustomization.yaml
  - Cron cadence proof — worst inter-run gap = 6 days (≤ 6, acceptance met)
---

## Prompt

alid token returns 200; with a tampered token returns 403 and emits a security-event log line.### T047 [US1] [P] Watch renewer CronJob**Task**: `watch_renewer.py` as a Kubernetes CronJob (every 6 days) at `services/gmail-integration/src/watch_renewer.py` + `deployments/k8s/base/gmail-integration/cronjob.yaml`.**Acceptance**: manual trigger renews the watch() and logs a renewal event; CronJob schedule shows next-run ≤ 6 days out.Follow the same high-quality patterns used in previous channel integrations (T034–T036) and K8s manifests (T040–T041).Use **PHR 034** for this batch.Stay strictly within T045–T047.Begin implementation now.

## Response snapshot

Strictly scoped to T045 + T046 + T047 within Sub-phase 4 (Gmail Channel).
Same dependency-injected Protocol + lazy-import + frozen-dataclass house
style as T034 / T036, same K8s manifest style as T040 / T041.

T045 — Gmail OAuth 2.0 flow:

- `services/gmail-integration/src/oauth.py` owns three concerns
  through a single module: `OAuthClientConfig.from_env()` reads the
  T014-projected `GMAIL_OAUTH_CLIENT_ID` + `GMAIL_OAUTH_CLIENT_SECRET`;
  `RefreshTokenStore` Protocol with `EnvRefreshTokenStore` (runtime),
  `AwsSecretsManagerStore` (CLI write-through against the same
  `crm-phase3/gmail-integration/oauth-token` secret the T014
  ExternalSecret reads), and `InMemoryRefreshTokenStore` (test seam);
  `GmailOAuth.get_credentials()` builds a `google.oauth2.credentials.Credentials`,
  refreshes the access token in-process, and enforces a strict scope
  floor — granted scopes MUST equal `(gmail.readonly, gmail.send)`
  exactly so a leaked higher-privilege token cannot silently widen
  the service's reach.
- CLI `python -m services.gmail_integration.oauth authorize` walks
  the operator through Google's installed-app flow with
  `access_type=offline` + `prompt=consent` (forces a fresh
  refresh-token issue even on re-auth), persists via
  `AwsSecretsManagerStore`, and exits 0. `verify` re-loads the token
  through `EnvRefreshTokenStore` + forces a refresh round-trip — the
  smoke check the runbook will eventually wire into `kubectl exec`.
- All Google client libs lazy-imported; tests use a sys.modules patch
  so unit tests run on stdlib + pydantic only.

T046 — Pub/Sub push endpoint with OIDC verification:

- `services/gmail-integration/src/pubsub_handler.py` exposes
  `POST /pubsub/push`. Order of operations is verify-before-decode so
  a forged request never reaches the JSON parser: bearer extraction →
  Google OIDC verify (signature + issuer ∈ Google's two strings +
  audience match + email matches `PUBSUB_PUSH_SERVICE_ACCOUNT` +
  `email_verified == True`) → base64 decode → Pydantic v2
  `GmailNotification` → handler dispatch.
- The single canonical security-event log line
  (`event="gmail.pubsub.security_violation"`) fires from one helper
  with three reasons (`missing_bearer_token`, `oidc_verification_failed`,
  + future ones added in the same site). That's the binary T046
  acceptance gate — operators alert on the event name in Loki.
- Malformed payloads are logged + acked (`200 status=discarded`) so
  Pub/Sub doesn't loop forever on a permanent decode failure;
  malformed is *not* a security event.
- Pydantic v2 migrated to `ConfigDict(populate_by_name=True)` — zero
  warnings on the test run.

T047 — Watch renewer CronJob:

- `services/gmail-integration/src/watch_renewer.py` — `renew_watch()`
  is the pure core (injected `GmailUsersWatchClient` Protocol, calls
  `users.watch`, emits exactly one `gmail.watch.renewed` log record,
  returns a frozen `WatchRenewal`); `main()` is the CronJob entry
  point with explicit exit codes (64 = config invalid, 1 = renewal
  failed, 0 = success) and structured JSON-formatted logs.
- `deployments/k8s/base/gmail-integration/cronjob.yaml` schedule
  `17 4 */6 * *` — fires on the 1st/7th/13th/19th/25th/31st at
  04:17 UTC. Parametric sweep across all 31 day-of-month start
  positions confirms worst-case inter-run gap = 6 days exactly,
  meeting the `≤ 6 days` acceptance line with no slack.
- `concurrencyPolicy: Forbid` (no stacking), `restartPolicy: OnFailure`,
  `backoffLimit: 2`, `ttlSecondsAfterFinished: 86400`, the same
  read-only-root + non-root + dropped-capabilities securityContext
  shape as T040 / T041 with a unique uid (10002) so the three Phase 3
  tiers can never silently impersonate each other.

## Outcome

- ✅ Impact: T045 + T046 + T047 deliverables in place; gmail-integration
  service has its OAuth flow, secure Pub/Sub push endpoint, and a
  scheduled watch-renewer that prevents the silent expiry failure.
- 🧪 Tests: 28 passed in 5.02s across the gmail-integration suite
  (oauth: 11, pubsub_handler: 6, watch_renewer: 11). yaml.safe_load_all
  PASS on cronjob.yaml + kustomization.yaml. Cron cadence proven
  ≤ 6 days.
- 📁 Files: 8 new under `services/gmail-integration/`, 1 new at
  `deployments/k8s/base/gmail-integration/cronjob.yaml`,
  `kustomization.yaml` updated, `specs/001-phase3-integration/tasks.md`
  updated.
- 🔁 Next prompts: operator-side staging authorize + cluster apply +
  end-to-end Pub/Sub round-trip; T048 (`history_checkpoint.py`) is the
  next sequential task in this sub-phase.
- 🧠 Reflection: putting the scope-floor check inside `GmailOAuth`
  rather than relying on Google's client-side filter means a
  credential-creep attack (operator accidentally granting
  `gmail.modify` during re-auth) is caught at runtime by *this*
  service, not by hoping the IAM review notices.

## Evaluation notes (flywheel)

- Failure modes observed: initial test run failed because
  `importlib.util.module_from_spec` doesn't register in `sys.modules`
  by default and the dataclass module-resolution path needs it — fixed
  by `sys.modules["gmail_oauth"] = oauth` before `exec_module`. Same
  fix applied to the pubsub_handler + watch_renewer test files
  preemptively. Pydantic v2 emitted two `class Config:` deprecation
  warnings on first run; migrated to `ConfigDict` for clean output.
- Graders run and results (PASS/FAIL): pytest PASS (28/28); YAML
  PASS; cron parametric sweep PASS (worst gap 6d).
- Prompt variant (if applicable): n/a
- Next experiment (smallest change to try): wire a `verify` invocation
  into the gmail-integration deployment's readinessProbe so a
  silently-rotated-out token is caught at pod start instead of at
  first business call.
