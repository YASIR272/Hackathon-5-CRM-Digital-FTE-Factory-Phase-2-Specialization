# External Secrets — Phase 3 (AWS Secrets Manager)

**Task**: T014 (Sub-Phase 1 — Foundation Hardening)
**ADR**: [001-external-secret-store.md](../../../history/adr/001-external-secret-store.md)

## Overview

Secrets for every Phase 3 service are stored in **AWS Secrets Manager** and
projected into the cluster by the **External Secrets Operator (ESO)**. The
cluster never holds long-lived AWS credentials — ESO authenticates via
**IRSA** (IAM Roles for Service Accounts).

## Layout

```
deployments/k8s/secrets/
├── 00-namespace.yaml                     # external-secrets namespace
├── 01-service-accounts.yaml              # IRSA-annotated ServiceAccounts per service
├── 10-clustersecretstore.yaml            # cluster-wide AWS SM store (jwt/IRSA)
├── 20-externalsecret-api.yaml            # crm-phase3/api/*
├── 20-externalsecret-agents.yaml         # crm-phase3/agents/*
├── 20-externalsecret-kafka-consumer.yaml # crm-phase3/kafka-consumer/*
├── 20-externalsecret-gmail.yaml          # crm-phase3/gmail-integration/*
└── 20-externalsecret-whatsapp.yaml       # crm-phase3/whatsapp-integration/*
```

Numeric prefixes (`00-`, `01-`, `10-`, `20-`) give `kubectl apply -f .` a stable
apply order when this directory is not yet under Kustomize (see sub-phase 2
`deployments/k8s/base/` for the Kustomize integration).

## AWS Secrets Manager naming convention

```
crm-phase3/<service>/<purpose>
```

Examples:

| Service                | Secret name (AWS SM)                       |
|------------------------|--------------------------------------------|
| api                    | `crm-phase3/api/db-url`                    |
| api                    | `crm-phase3/api/redis-url`                 |
| api                    | `crm-phase3/api/pii-encryption-key`        |
| api                    | `crm-phase3/api/pii-fp-key`                |
| api                    | `crm-phase3/api/recaptcha-secret`          |
| agents                 | `crm-phase3/agents/openai-api-key`         |
| kafka-consumer         | `crm-phase3/kafka-consumer/kafka-sasl`     |
| gmail-integration      | `crm-phase3/gmail-integration/oauth-token` |
| gmail-integration      | `crm-phase3/gmail-integration/pubsub-sa`   |
| whatsapp-integration   | `crm-phase3/whatsapp-integration/auth-token` |

## Refresh cadence

* **1 hour** for most secrets — balances rotation lag against AWS SM cost.
* **15 minutes** for the Gmail OAuth token (it refreshes via the rotation
  workflow described in ADR 001 and must be re-pulled promptly).

## Verification

After apply:

```bash
kubectl -n external-secrets get clustersecretstore aws-secrets-manager
kubectl -n crm-staging     get externalsecret
kubectl -n crm-staging     get secret <service>-secrets -o jsonpath='{.data}'
```

All five ExternalSecret resources must appear in `kubectl get externalsecret`
and the operator must report `Ready=True` within the configured refresh
interval.
