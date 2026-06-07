# phase4/staging

Staging deployment automation and the **environment delta** for the `crm-staging`
namespace. This folder does **not** re-declare the application — the canonical
Kubernetes base and overlays live in `../../deployments/k8s/`.

## What lives here

| File / dir                  | Purpose                                                            |
|-----------------------------|-------------------------------------------------------------------|
| `kustomization.yaml`        | Phase 4 overlay — references the Phase 3 base, pins staging values |
| `deploy.sh`                 | Idempotent deploy script (render → diff → apply → wait → smoke)    |
| `values.staging.env`        | Non-secret staging config (image channel, replica counts, hosts)   |
| `images.lock`               | Pinned image digests applied for the current staging release       |
| `rollback.sh`               | One-command rollback to the previous known-good revision           |

> **Secrets never live here.** They are injected via ExternalSecret /
> ClusterSecretStore as defined in the Phase 3 base. This folder only holds
> non-sensitive configuration.

## Conventions

- **Single source of truth:** all workload manifests come from
  `../../deployments/k8s/base`. The overlay here only patches what is
  environment-specific (namespace, image tags, replicas, ingress hosts).
- **Render before apply:** every change must pass `kubectl kustomize .`
  cleanly and be reviewed via `kubectl diff` before `apply`.
- **Image tags are injected by CI**, not committed. Placeholders render
  deterministically for local validation.

## Quick commands

```bash
# Render (dry, no cluster needed)
kubectl kustomize phase4/staging

# Diff against live staging
kubectl diff -k phase4/staging

# Deploy
./phase4/staging/deploy.sh

# Rollback
./phase4/staging/rollback.sh
```

## Relationship to `deployments/k8s/overlays/staging`

The Phase 3 overlay at `deployments/k8s/overlays/staging/` is the **manifest**
overlay (namespace + image mapping). The folder here is the **operational**
overlay — it wraps that with deploy/rollback/smoke automation. Keep them in
sync; do not fork the manifests.
