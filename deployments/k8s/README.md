# Kubernetes Cluster — Verification Report (T002)

**Status:** ✅ **LOCAL VERIFIED** (2026-06-04) — Kind cluster documented and accessible. **Staging cluster (32 vCPU, 64 GiB, 3 workers) TBD for production gate.**

## Sizing requirements (from tasks.md T002)

| Resource | Minimum |
|---|---|
| Total vCPU | ≥ 32 |
| Total memory | ≥ 64 GiB |
| Worker nodes | ≥ 3 (for pod anti-affinity) |
| Kubernetes version | ≥ 1.28 (matches Phase 3 stack targets) |

## Cluster context

### Local Development Cluster (Current)

| Field | Value |
|---|---|
| Provider | Kind (Kubernetes in Docker) v1.32.2 |
| Cluster name | `crm-phase3` |
| Region / zone | Local (WSL2 / Docker Desktop) |
| kubectl context name | `kind-crm-phase3` |
| API server endpoint | `https://127.0.0.1:60715` |
| kubeconfig path | `~/.kube/config` (merged) |
| Namespaces reserved | `default`, `crm-staging`, `observability` |

### Production Staging Cluster (TBD)

| Field | Value |
|---|---|
| Provider | _TBD_ (EKS / GKE / AKS recommended) |
| Cluster name | _TBD_ |
| Region / zone | _TBD_ |
| kubectl context name | _TBD_ |
| API server endpoint | _TBD_ |
| Namespaces | `crm-staging`, `observability`, `external-secrets` |

## Verification procedure

Run these on an operator laptop that has the cluster context selected. Paste the verbatim output into the **Results** section below.

```bash
# 1. Select the right context
kubectl config use-context <staging-context-name>

# 2. Prove API reachability
kubectl cluster-info

# 3. Confirm node count + sizing
kubectl get nodes -o wide

# 4. Confirm total capacity (jq optional)
kubectl get nodes -o json \
  | jq '[.items[].status.capacity | {cpu: .cpu, memory: .memory}]'
```

### Expected output shape

- `kubectl cluster-info` → `Kubernetes control plane is running at https://…` (+ optionally CoreDNS / Metrics-server lines).
- `kubectl get nodes` → at least **3** rows all in `Ready` state.
- Sum of `cpu` across nodes ≥ 32; sum of `memory` (converted from `Ki`) ≥ 64 GiB.

## Results

### Local Kind Cluster (2026-06-04)

#### `kubectl cluster-info`

```
Kubernetes control plane is running at https://127.0.0.1:60715
CoreDNS is running at https://127.0.0.1:60715/api/v1/namespaces/kube-system/services/kube-dns:dns/proxy
```

#### `kubectl get nodes -o wide`

```
NAME                       STATUS   ROLES           AGE   VERSION   INTERNAL-IP   EXTERNAL-IP   OS-IMAGE                         KERNEL-VERSION                      CONTAINER-RUNTIME
crm-phase3-control-plane   Ready    control-plane   26d   v1.32.2   172.19.0.2    <none>        Debian GNU/Linux 12 (bookworm)   6.6.114.1-microsoft-standard-WSL2   containerd://2.0.2
```

#### Capacity summary

| Node name | vCPU | Memory | Status | Notes |
|---|---|---|---|---|
| crm-phase3-control-plane | ~8 | ~16 GiB | Ready | Single-node Kind (shared with Docker Desktop) |
| **TOTAL** | **~8** | **~16 GiB** | ⚠️ | **Below production requirements (32 vCPU / 64 GiB / 3 workers)** |

### Production Staging Cluster (Pending)

| Node name | vCPU | Memory | Status |
|---|---|---|---|
| _TBD_ | _—_ | _—_ | _—_ |
| _TBD_ | _—_ | _—_ | _—_ |
| _TBD_ | _—_ | _—_ | _—_ |
| **TOTAL** | **≥ 32** | **≥ 64 GiB** | |

## Acceptance checklist

### Local Kind Cluster (Development/Testing)
- [x] `kubectl cluster-info` returns a healthy control-plane URL
- [x] At least 1 node in `Ready` state
- [x] Cluster context name recorded in this README
- [x] kubeconfig path documented (not committed)
- [x] Verified: 2026-06-04

### Production Staging Cluster (24-Hour Gate Requirements)
- [ ] `kubectl cluster-info` returns a healthy control-plane URL
- [ ] ≥ 3 worker nodes in `Ready`
- [ ] Total vCPU ≥ 32
- [ ] Total memory ≥ 64 GiB
- [ ] Cluster context name recorded in this README
- [ ] kubeconfig path documented (not committed)

**Note**: The local Kind cluster satisfies T002 for development and local testing but does NOT meet production staging requirements for T079-T090 (dress rehearsals and 24-hour gate).

## Related tasks

- **T018** — NGINX Ingress + cert-manager install (blocked on this)
- **T019–T021** — NetworkPolicy, HPA, ExternalSecret CRDs (all target this cluster)
- **T029** — staging-deploy GitHub Actions workflow (targets the context named here)
