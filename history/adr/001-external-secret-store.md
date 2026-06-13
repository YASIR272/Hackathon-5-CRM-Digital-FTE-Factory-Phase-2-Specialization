# ADR 001: External Secret Store Selection

- **Date:** 2026-04-21
- **Feature:** 001-phase3-integration
- **Task:** T004
- **Deciders:** Phase 3 integration working group
- **Related:** T014 (External Secrets Operator install), T008 (secret rotation log), T021 (ExternalSecret CRDs per service)

## Status

Accepted.

## Context

Phase 3 moves the CRM Digital FTE Factory from Phase 2 (single-node, `.env`-driven) to a multi-service Kubernetes staging cluster that hosts the API, agents, Kafka consumers, DLQ handler, and the new Gmail / WhatsApp / web-form integrations. The 24-hour production gate (M6) cannot pass with plaintext secrets mounted from files or committed to git: it would fail the constitution's §Security principle on day one and leave a forensically uninvestigable audit trail.

Concretely, the platform must provide:

- **Zero plaintext in git, images, or ConfigMaps.** OpenAI API keys, Gmail OAuth client secrets + refresh tokens, Twilio account SID + auth token, `pgcrypto` master key for PII encryption, and Kafka credentials must all be fetched at pod start and refreshed in-place.
- **Native Kubernetes integration via External Secrets Operator (ESO).** ESO is already committed in T014, so the store must be a first-class ESO provider with a stable CRD mapping (`SecretStore` / `ClusterSecretStore` + `ExternalSecret`).
- **Rotation support.** T008 (`secret_rotation_log` append-only audit table) assumes secrets can rotate without pod restarts; the store must expose versioned secret values that ESO can pick up on its refresh interval.
- **Per-service scoping.** Each microservice gets its own least-privilege path into the store; compromise of the agents service must not expose the Gmail OAuth refresh token owned by `gmail-integration`.
- **Auditability.** Every read and rotation must produce a log line identifying the caller, the secret, and the timestamp, feeding into the Phase 3 observability stack (Loki + PII-redaction library).
- **24-hour availability during the M6 gate.** The store is in the critical path of every pod restart during chaos injection; unavailability cascades into `ImagePullBackOff`-style stall loops.

The team is **not** multi-cloud and has settled on a single hyperscaler for staging and future production. AWS was selected for compute, networking, and managed Postgres in Phase 2. There is no in-house platform team to run Vault as a 24×7 service, and 1Password Connect is already used for human credential vaulting (laptops, CI tokens) but not for workload secrets.

## Decision

**Use AWS Secrets Manager as the external secret store for all Phase 3 workload secrets**, accessed from the staging Kubernetes cluster via External Secrets Operator with an IAM Roles for Service Accounts (IRSA) identity per service namespace.

The decision is driven by three facts that the alternatives cannot match on the Phase 3 timeline:

1. AWS is already the chosen hyperscaler, so IRSA gives us **keyless authentication** from pod to secret store — no bootstrap-secret problem to solve.
2. AWS Secrets Manager has native, first-party **automatic rotation** via Lambda rotators and **versioning with staging labels** (`AWSCURRENT`, `AWSPENDING`, `AWSPREVIOUS`), which maps cleanly onto T008's rotation-log contract and lets us do zero-downtime rotations by updating the pending version, verifying, then promoting.
3. ESO's `aws` provider is one of the most mature integrations (used by thousands of production clusters) and supports the `SecretsManager` store type with per-key JSON projection, which matches how we model multi-field secrets (e.g. Twilio SID + token as one versioned object).

## Alternatives Considered

### Option 1: HashiCorp Vault

**Pros**
- Gold standard for secrets management; richest feature set (dynamic DB credentials, PKI, transit encryption, response wrapping, leases, Shamir unseal).
- Cloud-agnostic; the same configuration would work if we ever left AWS.
- Kubernetes auth backend + Vault Agent Injector are extremely well documented.
- Policy-as-code via HCL gives fine-grained RBAC beyond what most managed stores expose.

**Cons**
- **Significant operational burden.** Self-hosted Vault requires an HA cluster (3+ nodes), a durable storage backend (Raft or Consul), auto-unseal wiring (KMS), and a disciplined upgrade cadence. HCP Vault removes most of this but at roughly 3–5× the effective cost of AWS Secrets Manager for our secret volume, plus an additional vendor relationship.
- **Bootstrap secret problem is non-trivial.** Unless we use IRSA to assume a role that can authenticate to Vault, we need to manage a Kubernetes auth token lifecycle ourselves — more moving parts during chaos-testing.
- **Team skill gap.** No one on the Phase 3 rotation has operated Vault in production; learning on the way to a 24-hour gate is schedule risk, not value.
- Rotation is powerful but must be built per-secret-type via Vault's rotation plugins; for opaque third-party credentials like Twilio's auth token, we would end up scripting rotation ourselves anyway.

**Verdict:** Feature-complete but over-served for Phase 3. Reconsider if we go multi-cloud or need dynamic DB credentials at scale.

### Option 2: AWS Secrets Manager (**chosen**)

**Pros**
- **Zero-ops managed service.** No nodes to run, patch, or back up; SLA is AWS's, not ours.
- **IRSA-based auth** eliminates long-lived bootstrap secrets — pods assume an IAM role via a projected ServiceAccount token, and ESO does the rest.
- **First-party rotation primitives** (Lambda rotators, `AWSPENDING` staging label, scheduled rotation windows) map onto T008's rotation log with minimal custom code.
- **CloudTrail-native auditing** — every `GetSecretValue`, `PutSecretValue`, `RotateSecret` is logged with caller identity; feeds our Loki pipeline via the CloudTrail → CloudWatch → OpenTelemetry path planned in sub-phase 2.
- **JSON secret projection** — we can store a multi-field credential (e.g. `{sid, token}`) as one versioned object and select specific keys into a Kubernetes Secret via ESO `data.remoteRef.property`.
- **Predictable cost** at ~$0.40/secret-month + $0.05 per 10k API calls — well under $20/month at Phase 3 secret volume.

**Cons**
- **Vendor lock-in to AWS.** Leaving AWS later means a migration, though the ESO abstraction + consistent secret naming shields consuming code.
- **Regional availability domain.** Secrets Manager is regional; a region outage blocks pod starts in that region. Mitigated by multi-region replication (a toggle, paid per replica) for the handful of critical gate-blockers if we choose.
- **Rotation requires Lambda** for anything non-trivial. For third-party credentials (Twilio, OpenAI) without a rotation API, "rotation" reduces to scheduled human-initiated updates — still fine, but not truly automatic.
- **No dynamic credentials** like Vault's DB engines. Irrelevant for Phase 3 (our Postgres creds are pgcrypto-owned, not per-request).

### Option 3: 1Password Connect

**Pros**
- Already in-house for human credentials, so no new vendor onboarding.
- Simple self-hosted sidecar/server model; minimal learning curve.
- Clean REST API; good Kubernetes provider for ESO exists.
- Strong UX for the humans who own the secrets.

**Cons**
- **Not designed for high-throughput machine-to-machine workloads.** 1Password Connect's architecture is a vaulted service fronted by a small HA cluster, optimized for infrequent pod reads and human access. Under the 24h gate's chaos-triggered pod churn (hundreds of restarts/hour) we would be leaning on it in a mode it wasn't sized for.
- **No native rotation concept.** Secrets are static entries; versioning exists but lacks an `AWSPENDING`-equivalent staged promotion workflow. T008's rotation audit would be all-manual.
- **Still requires a bootstrap credential** (the Connect server token) held somewhere, typically in a Kubernetes Secret — which re-introduces the exact problem we are solving.
- **Audit trail** exists but is centered on human activity streams, not fine-grained CloudTrail-style API auditing.
- **No IRSA-equivalent.** Authentication is API-token based; compromise of a pod's token exposes everything its Connect access grants until rotation.

**Verdict:** Excellent for human password vaulting; not a production-scale workload secret store. Keep it in its current role.

## Rationale

Four axes were compared; AWS Secrets Manager wins three and ties on the fourth.

| Axis | Vault (self-hosted) | Vault (HCP) | **AWS Secrets Manager** | 1Password Connect |
|---|---|---|---|---|
| **Security (auth model)** | K8s auth or IRSA-bridged | Same + managed | **IRSA — no bootstrap secret** | API token (bootstrap secret required) |
| **Ops complexity** | High (HA, unseal, upgrades) | Medium (vendor-run) | **Very low (fully managed)** | Medium (run the Connect server) |
| **Native rotation** | Per-plugin, flexible | Same | **Built-in: Lambda + staging labels** | Manual versioning only |
| **K8s / ESO integration** | Mature | Mature | **Mature** | Supported, less battle-tested |
| **Cost at Phase 3 volume** | $0 infra + ~2 FTE-days/month ops | ~$1,500–3,000/month | **~$15–30/month** | Included in existing license |
| **Audit pipeline fit** | App logs + Vault audit device | Same | **CloudTrail native → Loki** | Activity API, less granular |

The decisive factor is that we are **already an AWS shop** and have no counter-pressure (multi-cloud, on-prem, air-gap) that would justify paying the Vault operational tax or accepting the bootstrap-secret weakness of 1Password Connect. AWS Secrets Manager removes three attack-surface areas (bootstrap credential storage, self-hosted control-plane, out-of-date patches) in exchange for tighter AWS coupling — an acceptable trade for a 24-hour gate with a small team.

## Consequences

### Positive

- **Keyless pod → secret authentication** via IRSA removes the "secret for getting secrets" problem entirely.
- **Rotation is a first-class primitive**, not a bolt-on — T008's audit log can tail CloudTrail `RotateSecret` events for free.
- **Operational surface shrinks** — no Vault HA cluster to page on during the 24h gate.
- **Cost is deterministic and small** (~$20/month for Phase 3).
- **Per-service IAM policies** let us enforce least-privilege (agents cannot read `gmail-integration/oauth-refresh-token`).
- **Multi-region replication is a flag**, not a re-architecture, if we ever promote staging to a multi-region production footprint.
- **CloudTrail → Loki** gives us a single searchable timeline across app logs and secret access, keyed by `correlation_id`.

### Negative

- **AWS vendor lock-in tightens.** Migration off AWS would require changing the ESO backend and secret naming, plus re-establishing rotation workflows.
- **Regional dependency.** A `us-east-1` outage blocks pod starts in that region. Budget covers multi-region replication for only the three gate-blocking secrets (OpenAI, Gmail refresh, Twilio).
- **Non-AWS third-party credential rotation is not truly automatic** — Twilio and OpenAI require a human-initiated update to the `AWSPENDING` version, then promotion. Documented in the runbook; T008's audit table captures the human actor.
- **Lambda rotator code** for rotatable secrets is additional surface to maintain (IAM permissions, test fixtures, failure alarms).

### Neutral

- Secret **consumption in application code** is unchanged: services read from the mounted Kubernetes Secret (managed by ESO), not directly from AWS. This decouples app code from the backing store choice.
- `.env` files remain valid for **local docker-compose development**; ESO is a staging-and-above concern.
- **pgcrypto master key** is stored in Secrets Manager like any other secret; Postgres-level encryption is unaffected.

## Implementation Notes

### Integration with External Secrets Operator (T014)

1. Install ESO into the `external-secrets` namespace via the upstream Helm chart, pinned to a specific chart version in `deployments/k8s/secrets/eso-values.yaml`.
2. Create one `ClusterSecretStore` named `aws-secretsmanager` that authenticates via IRSA — the ESO controller's ServiceAccount annotation points at an IAM role with `secretsmanager:GetSecretValue` + `secretsmanager:DescribeSecret` on the `crm-phase3/*` path prefix only.
3. Each service namespace (`crm-staging`, later per-service) gets its own `ServiceAccount` → IAM role mapping so per-service `ExternalSecret` resources can narrow access further (e.g. `gmail-integration` ServiceAccount's role only grants `secretsmanager:GetSecretValue` on `crm-phase3/gmail/*`).
4. `ExternalSecret` CRDs live under `deployments/k8s/secrets/<service>/` (T021); each declares `refreshInterval: 1h` and a `target.creationPolicy: Owner` so the managed Kubernetes Secret is deleted with the `ExternalSecret`.

### Secret naming conventions

- Path prefix: `crm-phase3/` (dev cluster may use `crm-phase3-dev/`).
- Per-service subtree: `crm-phase3/<service>/<purpose>`, e.g.:
  - `crm-phase3/openai/api-key` — scalar.
  - `crm-phase3/gmail/oauth-client` — JSON `{client_id, client_secret}`.
  - `crm-phase3/gmail/oauth-refresh-token` — scalar (rotated by Google-initiated flow).
  - `crm-phase3/twilio/account` — JSON `{sid, auth_token}`.
  - `crm-phase3/postgres/pgcrypto-master-key` — scalar.
- Kubernetes Secret names mirror the final path segment (e.g. `openai-api-key`) so consumers have a predictable mount name.
- Tags on every secret: `feature=001-phase3-integration`, `service=<name>`, `owner=<team>`, `rotation=<auto|manual>`.

### Rotation strategy (references T008)

- **Auto-rotatable** (Postgres `pgcrypto` master key, any AWS-native IAM access keys if we add them): scheduled rotation window of 90 days via a Lambda rotator; `AWSPENDING` is tested by a synthetic canary before `AWSCURRENT` promotion.
- **Manually rotatable third-party credentials** (OpenAI key, Twilio auth token, Gmail OAuth client secret): documented runbook step — operator writes the new value to `AWSPENDING`, runs the smoke-ping suite from `docs/external-accounts-verification.md`, then promotes to `AWSCURRENT` via `aws secretsmanager update-secret-version-stage`. Every promotion writes one row to the `secret_rotation_log` table (columns `secret_name`, `rotated_at`, `rotated_by`, `version_before`, `version_after`, all append-only per T008's trigger).
- **Gmail OAuth refresh token** is rotated by Google on every access-token grant; the Gmail integration service writes the new value back to Secrets Manager as a `PutSecretValue` on the existing secret id, then ESO propagates within the refresh interval. The append-only `secret_rotation_log` row is written by the service, not the operator.
- **ESO refresh interval** is 1h for third-party credentials and 15m for `pgcrypto-master-key`; pods read from the Kubernetes Secret which is updated in-place by ESO — services must tolerate in-place rotation (config reload on change or on-next-request pattern).

### Disaster-recovery and portability hedge

- Multi-region replicate only the three gate-blocking secrets (`openai/api-key`, `gmail/oauth-refresh-token`, `twilio/account`) to a secondary region. One line of Terraform per secret.
- Every `ExternalSecret` manifest is generic enough that swapping the `SecretStoreRef` to a Vault-backed store would be the only code change if we ever migrate — naming conventions and rotation semantics are store-agnostic.
