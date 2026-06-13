# ADR 002: Chaos Injection Framework Selection

- **Date:** 2026-04-21
- **Feature:** 001-phase3-integration
- **Task:** T005
- **Deciders:** Phase 3 integration working group
- **Related:** ADR 001 (external secret store), T006–T010 (idempotency + audit migrations), M6 (24-hour production gate), tasks T087–T094 (chaos sub-phase)

## Status

Accepted.

## Context

The Phase 3 feature spec defines an 11-condition binary gate (SC-010…SC-020) that the integrated platform must pass in a continuous 24-hour chaos-tested run before go-live. The gate is worthless if it is exercised only against a happy-path staging cluster — the whole point of the M6 milestone is to prove that the system survives pod kills, network partitions, Kafka broker outages, DNS blips, and Postgres failovers without losing messages, leaking PII, or breaching the latency SLO.

Concretely, the chaos tooling must provide:

- **Kubernetes-native control plane.** Faults are declared as Custom Resources that Kustomize and GitOps can diff; runbooks and the chaos suite live in the same repo as the services under test. Sidecar- or daemonset-injected faults only — nothing that requires bespoke cluster-admin tooling per experiment.
- **Fault palette that covers Phase 3's failure modes.** Pod kill, container kill, network delay/loss/partition (by label selector), DNS failure, Kafka broker stop (via pod/network chaos targeting the brokers), Postgres node failover (via pod chaos on the primary), clock skew, and CPU/memory pressure. The 24-hour gate script sequences these into a 96-step run.
- **Label-scoped blast radius.** Experiments target a pod set by label (e.g. `app=kafka-consumer`) and MUST NOT leak into the `observability` or `external-secrets` namespaces — a chaos leak into Loki would destroy our forensic trail mid-gate.
- **Schedulability and automation.** The gate script triggers experiments on a fixed timeline via `kubectl apply` against a CRD. It must be observable from Grafana (metrics) and Loki (logs) so we can correlate faults to SLO impact. An ad-hoc UI is acceptable but not required for the gate.
- **No production-time dependency.** Chaos CRDs live only in the chaos namespace; the operator is disabled in non-staging clusters. The tool must be removable without leaving sidecars or CNI hooks behind.
- **Safety brake.** Any experiment must be cancellable via a single `kubectl delete` of its CR, and there must be a cluster-wide "pause" mechanism we can hit from the runbook in under 30 seconds during the gate.

The team has settled on a single Kubernetes distribution for staging (matches ADR 001 context). There is no Argo / Tekton CI dependency in Phase 3 — gate orchestration uses a thin bash + `kubectl` driver, not a pipeline engine. The on-call rotation has prior exposure to Chaos Mesh via a previous project; no one has operated Litmus in production.

## Decision

**Use Chaos Mesh as the chaos injection framework for Phase 3's 24-hour gate and all subsequent chaos testing.**

The decision is driven by three facts the alternative cannot match on our constraints:

1. Chaos Mesh's fault palette is broader and matures faster for the **network, DNS, Kafka-broker, and clock-skew** faults that dominate the Phase 3 gate script — these are the hard ones, and Chaos Mesh ships them first-class via `NetworkChaos`, `DNSChaos`, `TimeChaos`, and `IOChaos`.
2. **Experiment authoring is a single CRD per fault**, with no orchestration-engine step in between. Our gate script is bash + `kubectl apply`; adding Argo Workflows to drive a Litmus ChaosEngine/ChaosExperiment/ChaosResult chain would introduce a new dependency we are explicitly avoiding.
3. The on-call rotation has **operational muscle memory** for Chaos Mesh. Introducing Litmus during the run-up to a 24-hour gate is schedule risk we choose not to take.

## Alternatives Considered

### Option 1: Chaos Mesh (**chosen**)

**Pros**
- **Broadest fault palette among K8s-native tools.** Single-CRD coverage for `PodChaos` (kill/failure/container-kill), `NetworkChaos` (delay/loss/duplicate/corrupt/partition), `DNSChaos`, `TimeChaos` (clock skew), `IOChaos`, `StressChaos` (CPU/memory), `HTTPChaos`, `KernelChaos`, `JVMChaos`. The Phase 3 gate uses 6 of these directly.
- **Simple CR model** — one fault = one CRD with a label selector, duration, and scheduler. No orchestration layer required, which matches our bash-and-`kubectl` gate driver.
- **Dashboard optional, not required.** The `chaos-dashboard` Deployment is a separate install step and is off by default. We skip it for the gate (we already have Grafana + Loki) and keep only the controller + daemonset running.
- **Strong label scoping.** `selector.namespaces` + `selector.labelSelectors` keep experiments out of observability and secrets namespaces; a `ClusterRole` restriction on the controller enforces it at the API-server level.
- **Schedules built in.** `Schedule` CRs let us express "every 8 hours pod-kill one kafka-consumer replica" without a cron pod.
- **Pause is first-class.** Annotating the experiment with `experiment.chaos-mesh.org/pause: "true"` halts it; deleting the CR reverses it. The runbook has a single `make chaos-pause-all` target.
- **Mature on EKS/GKE/AKS.** Used by multiple public postmortems (PingCAP themselves, Grab, LINE, Tencent); CNI compatibility with Calico and AWS VPC CNI is documented.
- **CNCF Sandbox (formerly Incubating),** actively maintained with monthly-ish releases, clean upgrade story via Helm chart values.

**Cons**
- **Privileged daemonset requirement.** Network and DNS chaos run as a privileged daemonset (`chaos-daemon`) on every node. That is a real, reviewable security footprint; we mitigate with a `PodSecurityPolicy`/Pod Security Admission `baseline` exception scoped to the `chaos-testing` namespace and disable the operator entirely outside staging.
- **Dashboard UI is weaker than Litmus's ChaosCenter** for human operators managing a large fault catalog. We are gate-driven and don't care, but a future ops team that likes click-ops would notice.
- **Less workflow orchestration.** If we ever need multi-step dependent chaos (fault A → wait for signal → fault B → rollback), we would bolt on a small driver ourselves; Litmus has this via Argo.
- **Kernel-level faults (`KernelChaos`) require BPF** and specific kernel versions — we are not using them in Phase 3, but worth noting.

### Option 2: Litmus

**Pros**
- **Workflow-first model** — `ChaosEngine` + `ChaosExperiment` + `ChaosResult` CRDs, orchestrated via Argo Workflows, enable complex dependent chaos runs that Chaos Mesh needs custom scripting for.
- **ChaosHub** is a pleasant discoverability layer: curated experiment library with versioned "probes" that assert SLO health mid-experiment.
- **SLO-aware experiments via probes** (HTTP, K8s resource, command, Prometheus) let you fail an experiment if a latency SLI breaches during the fault — elegant when you buy into the model.
- **CNCF Incubating,** strong corporate backing (Harness / MayaData lineage), mature commercial offering (Harness Chaos Engineering) if we ever want a vendor-supported path.
- **Weaker privileged footprint** than Chaos Mesh for pod-level experiments because many experiments are ephemeral Jobs rather than a long-running privileged daemonset.

**Cons**
- **Network/DNS chaos is noticeably thinner.** Network experiments are built on `pumba` or `tc` inside ephemeral Jobs, and partition semantics are less expressive than Chaos Mesh's `NetworkChaos.direction` + `target` selectors. For Phase 3's "partition Kafka broker from one consumer group" scenario, the Litmus recipe is multi-step and brittle; Chaos Mesh does it in one CR.
- **Argo Workflows is effectively required** for anything beyond the simplest experiment, especially to see results in ChaosCenter. Adding Argo to Phase 3 is a new operational dependency for a system we already keep minimal.
- **ChaosCenter is heavy.** The backend (Node.js + MongoDB) is a non-trivial install; we would pay for it even though we drive via kubectl, or skip it and lose the flagship UX.
- **No team experience.** Nobody on the rotation has debugged a stuck Litmus workflow at 3 AM. Chaos Mesh's single-CR model is easier to reason about when the gate is on fire.
- **Experiment authoring boilerplate.** ChaosEngine references a ChaosExperiment, which references an "app info" block and a probe set. Three YAMLs per fault vs. Chaos Mesh's one.

**Verdict:** Better if we wanted an SRE-style chaos platform we would run for years across many teams. Over-specified for Phase 3's 24-hour gate on a bash-driven staging cluster.

## Rationale

Six axes were compared; Chaos Mesh wins four, ties one, loses one (the one it loses — workflow orchestration — is not a Phase 3 requirement).

| Axis | **Chaos Mesh (chosen)** | Litmus |
|---|---|---|
| **Fault palette breadth (network/DNS/time/IO)** | **Broadest, single-CR** | Thinner, especially network/DNS |
| **Authoring model** | **One CRD per fault** | ChaosEngine + ChaosExperiment (+ optional probes) |
| **Orchestration dependency** | **None (bash + kubectl works)** | Argo Workflows effectively required for non-trivial runs |
| **SLO probes mid-experiment** | External (we use Grafana alerts + gate script) | **Built-in via probes** |
| **Privileged footprint** | **Long-lived daemonset** (ack'd) | Ephemeral Jobs, smaller surface |
| **Team operational familiarity** | **High** | None |
| **Dashboard UX** | Minimal, optional | **Rich ChaosCenter** (at install cost) |

The two axes where Litmus leads — probes and dashboard — are axes where **we already have better alternatives:** Grafana + Loki + our gate script handle SLO assertions and live observation natively. Paying Litmus's complexity price for capabilities we do not need is not a good trade.

The decisive factor is that the Phase 3 gate is driven by bash + `kubectl` and scored against Prometheus/Grafana, not against an in-framework probe engine. That orientation maps directly onto Chaos Mesh's design assumptions and fights Litmus's.

## Consequences

### Positive

- **Single operator install** (`chaos-mesh` namespace, Helm chart, dashboard disabled) gives us all 6 fault families the gate needs.
- **Gate script stays pure bash + kubectl.** No Argo, no workflow CRDs.
- **Label-scoped experiments** keep chaos contained; the controller's ClusterRole is restricted to the `crm-staging` and `chaos-testing` namespaces by RoleBinding, so an accidental selector typo cannot reach observability or external-secrets.
- **Pause brake is simple and auditable** — annotate or delete CR; the runbook has a make target.
- **Team velocity** — on-call already knows the mental model; training overhead is near-zero.
- **Clean removal** — Helm uninstall + daemonset deletion leaves no CNI hooks; CRDs are namespaced and deleted with the release.

### Negative

- **Privileged `chaos-daemon` on every node** is a real security-review item. Mitigation: install only in staging, Pod Security Admission exception scoped to `chaos-testing` namespace, quarterly review of the pinned image digest, CVE watch on the Chaos Mesh release channel.
- **No built-in probe engine.** We accept this because Grafana + Prometheus + the gate script already do the job, but it means every new SLO assertion has to be added in two places (chaos plan + Grafana dashboard).
- **Workflow gaps** — multi-step dependent chaos (fault A, measure, then fault B) requires a small bash driver. The 24-hour gate already has one, so the cost is zero now, but future complex scenarios will extend it.
- **Dashboard choice is binary** — we either install `chaos-dashboard` with its own auth burden, or skip it and manage via `kubectl`. We choose the latter.

### Neutral

- Chaos Mesh is deployed only in staging; **production clusters ship without the operator or daemonset**. Pod Security Admission in prod stays on `restricted`.
- Existing test tooling (pytest, Playwright E2E, k6 load) is orthogonal — Chaos Mesh does not replace or touch them.
- The **External Secrets Operator** from ADR 001 is unaffected; chaos experiments never target the `external-secrets` namespace.
- Postgres and Kafka **chaos targets are simulated via `PodChaos` on broker/primary pods**, not via the managed-service control plane; this is the same approach Litmus would use.

## Implementation Notes

### Install (staging only)

1. Create namespace `chaos-testing` with Pod Security Admission label `pod-security.kubernetes.io/enforce: privileged` scoped to this namespace only.
2. Install the Chaos Mesh Helm chart pinned to a specific version in `deployments/k8s/chaos/values.yaml`. Disable the dashboard (`dashboard.create=false`) and use the `chaos-daemon` DaemonSet on worker nodes only (tolerations exclude control-plane).
3. RoleBind the `chaos-controller-manager` to only the `crm-staging` and `chaos-testing` namespaces. Explicitly deny access to `observability`, `external-secrets`, and `kube-system` via a NetworkPolicy on the daemonset and an admission webhook rule.
4. Label all production clusters with `chaos.disabled=true` and add an admission-time check so installation into a prod cluster fails fast.

### Repository layout

All experiments live under `tests/chaos/` and are version-controlled with the service code:

```
tests/chaos/
  pod/
    kill-kafka-consumer.yaml        # PodChaos, 1 replica every 8h
    kill-api-random.yaml            # PodChaos, 1 pod every 30m
  network/
    partition-kafka-broker.yaml     # NetworkChaos, direction: to, broker label
    latency-openai-egress.yaml      # NetworkChaos, 200ms +/- 50ms, 5m
    dns-failure-external.yaml       # DNSChaos, failure on *.openai.com, 30s
  time/
    skew-api-pods.yaml              # TimeChaos, +5s, 1m
  io/
    stress-postgres-disk.yaml       # IOChaos on the pgcrypto volume, 90% latency
  stress/
    cpu-agents-70pct.yaml           # StressChaos, 70% CPU, 10m
  gate/
    24h-schedule.yaml               # Schedule CR orchestrating the sequence
```

### Gate script integration (M6)

- The bash gate driver (`tests/chaos/gate/run.sh`) applies experiments by filename on a fixed timeline, asserts SLO health via `curl` against Grafana-hosted Prometheus rules, and records each step in a run log ingested by Loki under `stream=chaos-gate`.
- Correlation IDs for each experiment are injected as a Chaos Mesh CR annotation (`gate.phase3/step`) so Loki queries can join chaos events to application logs.
- The 11 binary gate conditions (SC-010…SC-020) are asserted by the driver reading Prometheus query results before, during, and after each experiment. A single condition failure aborts the gate and captures the last 10 minutes of Loki, trace IDs from Tempo, and `kubectl describe` on the targeted workload.

### Safety brakes

- `make chaos-pause-all` → `kubectl annotate chaosexperiment --all experiment.chaos-mesh.org/pause=true -n chaos-testing`.
- `make chaos-wipe` → deletes all experiments and schedules in the chaos-testing namespace; leaves the controller running.
- `make chaos-uninstall` → Helm uninstall + namespace deletion; used post-gate or on incident.
- The controller is configured with `--leader-elect=true`; a single `kubectl scale deploy chaos-controller-manager --replicas=0` disables fault injection cluster-wide as a final brake.

### Observability

- Chaos Mesh emits Prometheus metrics out of the box (`chaos_mesh_experiments`, `chaos_mesh_emitted_events`); we scrape them via the existing Prometheus config and add a "Chaos state" row to the channel-health Grafana dashboard.
- Every experiment CR produces Kubernetes events that are ingested by Promtail/Loki; log lines are tagged with `experiment_name` and `target_namespace` for easy filtering.

### Portability hedge

- Experiment specs are authored against stable Chaos Mesh APIs (`chaos-mesh.org/v1alpha1`). If we ever migrate to Litmus, the mapping is experiment-by-experiment manual but mechanical; the label selectors and fault parameters translate 1-to-1 for pod/network chaos, less cleanly for DNSChaos and TimeChaos (Litmus lacks direct equivalents).
