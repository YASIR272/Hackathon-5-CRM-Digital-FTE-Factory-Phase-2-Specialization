# 24-Hour Gate — Pre-Flight Checklist (T083)

**Run this checklist exactly 24 hours before T+0.** It is the go/no-go gate for
the Phase 3 24-hour production run. If any **STOP** item fails, the run does not
start until it is resolved and re-checked.

| | |
|---|---|
| **Gate run date** | `__________` |
| **Scheduled T+0** | `__________` (24h after this checklist) |
| **Run coordinator** | `__________` |
| **Checklist completed by** | `__________` |
| **Go / No-Go decision** | ⬜ GO ⬜ NO-GO |

> **Conventions**
> - `kubectl` context is `staging-24h` (the clean gate namespace, T084) unless noted.
> - Every ⬜ must be ticked with initials + timestamp. Unchecked = blocking.
> - **STOP** = hard blocker; **WARN** = note it, coordinator decides.

---

## 1. External Dependency Status Scan (STOP on any incident)

Check each provider's public status page **and** fire a live smoke ping
(`docs/external-accounts-verification.md`, T003). No dependency may be in an
active incident or degraded state at T-24h.

| Dependency | Status page | Smoke ping | State | ✅ |
|---|---|---|---|---|
| Google Workspace (Gmail API) | status.cloud.google.com | `python tests/e2e/obs_smoke/smoke.py` via Gmail probe | ⬜ Operational | ⬜ |
| Google Cloud Pub/Sub | status.cloud.google.com | publish→pull round-trip on the support topic | ⬜ Operational | ⬜ |
| Twilio (WhatsApp Sandbox) | status.twilio.com | sandbox join-code echo | ⬜ Operational | ⬜ |
| OpenAI API | status.openai.com | 1-token completion + **24h budget headroom check** | ⬜ Operational | ⬜ |
| AWS Secrets Manager (ESO) | health.aws.amazon.com | `kubectl get externalsecret -n staging-24h` all `SecretSynced` | ⬜ Operational | ⬜ |
| Container registry (GHCR) | githubstatus.com | `docker pull` the pinned gate images | ⬜ Operational | ⬜ |

- ⬜ **STOP**: No dependency above is in an active incident.
- ⬜ **STOP**: OpenAI budget headroom ≥ projected 24h spend (see capacity calc in §5) **× 1.5**.

---

## 2. Clean Environment Provisioned (STOP)

The gate runs in a throwaway namespace (T084) so it starts from known-empty state.

- ⬜ `kubectl apply -k deployments/k8s/overlays/staging-24h` applied cleanly.
- ⬜ `kubectl get all -n staging-24h` shows the full stack **healthy** (all pods `Running`/`Ready`, 0 `CrashLoopBackOff`).
- ⬜ `gate-bootstrap` Job completed `0/1 → Complete` (migrations applied to an empty DB).
- ⬜ DB is empty of prior gate data:
  ```sql
  SELECT count(*) FROM tickets;            -- expect 0
  SELECT count(*) FROM processed_messages; -- expect 0
  ```
- ⬜ Fresh Kafka topics exist, including DLQ:
  ```bash
  kafka-topics.sh --bootstrap-server kafka:9092 --list | grep -E 'inbound\.|\.dlq'
  # expect: inbound.{email,whatsapp,webform}, tickets.created, responses.generated,
  #         and the 4 .dlq topics
  ```
- ⬜ All ExternalSecrets synced (`STOP` if any `SecretSyncError`).

---

## 3. Dry-Run Secret Rotation (STOP)

Prove the T+18h secret-rotation chaos event is safe **before** committing to the run.

- ⬜ Run the rotation injector in dry mode against a non-critical secret:
  ```bash
  python tests/chaos/injectors/secret_rotation.py --enable --type api-key --method both
  ```
- ⬜ Observe **zero** auth failures during/after rotation:
  ```promql
  sum(increase(auth_failures_total[10m]))   # expect 0
  ```
- ⬜ `secret_rotation_log` recorded the rotation (append-only, T008):
  ```sql
  SELECT secret_name, rotated_at, version_before, version_after
  FROM secret_rotation_log ORDER BY rotated_at DESC LIMIT 1;
  ```
- ⬜ Services picked up the new secret (SIGHUP path + short-lived-token path both verified).

---

## 4. Re-Baseline Load Test (STOP on regression)

Confirm the system still meets baseline SLOs before stacking chaos on top.

- ⬜ Run the k6 sustained baseline (short re-baseline, not the full soak):
  ```bash
  k6 run tests/load/k6/sustained.js   # 1000 msg/min, 33/33/34 mix
  ```
- ⬜ p95 latency < **3s** (SC-013), p99 < **8s** under the embedded spike (SC-014).
- ⬜ 5xx rate < **0.5%** (SC-010).
- ⬜ Zero message loss: submitted == tickets created (SC-011).
- ⬜ **WARN** if any metric is within 10% of its threshold — coordinator notes it.

---

## 5. Observability & Capacity Readiness (STOP)

- ⬜ Observability smoke passes end-to-end (T030):
  ```bash
  OBS_SMOKE_LIVE=1 python tests/e2e/obs_smoke/smoke.py
  # all three signals (Tempo trace + Loki log + Prom metric) correlate by one id
  ```
- ⬜ All 4 Grafana dashboards load without query errors (api-slo, kafka-consumer-lag, agent-cost, channel-health).
- ⬜ Alertmanager routes to the on-call pager (fire a synthetic test alert; confirm page received).
- ⬜ **Capacity calc** recorded: projected 24h message volume, OpenAI tokens, $ spend, peak replicas.
- ⬜ HPA headroom: cluster can satisfy every HPA's `maxReplicas` simultaneously (no quota wall).

---

## 6. Chaos Plan & Traffic Profile Validated (STOP)

- ⬜ Chaos schedule validates (T086):
  ```bash
  python tests/chaos/scenarios/run_plan.py --validate   # ✅ VALID, exit 0
  ```
- ⬜ Scaled dry-run fires every event in the right order (T086):
  ```bash
  python tests/chaos/scenarios/run_plan.py --dry-run --speedup 96   # 24h in ~15m
  ```
- ⬜ Traffic profile loads and matches the 24h spec (T085):
  ```bash
  python tests/chaos/generator/traffic_gen.py --profile tests/chaos/generator/profiles/24h.yaml --enable --duration 10
  # 10-min dry-run reproduces 40/35/25 mix + 100 baseline in dashboards
  ```

---

## 7. People & Process (STOP)

- ⬜ On-call rotation confirmed: every shift has a named **primary + secondary** (`docs/24h-oncall-schedule.md`, T087).
- ⬜ Each on-call has tested `kubectl` access to `staging-24h` + pager access.
- ⬜ Runbook (`docs/runbook.md`) and playbook (`docs/oncall-playbook.md`) links posted in the war-room channel.
- ⬜ Spot-check checklist (`docs/24h-spotcheck.md`, T089) is ready for the post-run pass.
- ⬜ Roll-back plan reviewed: if the gate must abort, the namespace is deleted and a fresh run is scheduled (no mid-flight patching — Constitution Principle III).

---

## Go / No-Go

- ⬜ **All STOP items above are ticked.**
- ⬜ No external dependency in incident state.
- ⬜ Coordinator sign-off: `__________________  (initials)  __________ (time)`

**Decision**: ⬜ **GO** — proceed to T+0 / ⬜ **NO-GO** — remediate and re-run this checklist.

---

*Checklist T083 · Phase 3 24-hour gate · keep the completed copy with the run artifacts at `docs/artifacts/24h-run-<date>/`.*
