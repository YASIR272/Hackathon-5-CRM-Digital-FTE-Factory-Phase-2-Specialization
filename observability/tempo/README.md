# Tempo (T025)

Distributed-trace store for `crm-phase3` staging. Tempo runs in single-binary
mode in the `monitoring` namespace; OTLP receivers accept traces from every
service via the SDK wired in by T026.

## Files

| File | Purpose |
|---|---|
| `values-staging.yaml` | Helm values for `grafana/tempo` chart in single-binary mode. OTLP receiver on 4317 (gRPC) + 4318 (HTTP). 7-day retention on a 30 GiB PVC. metrics-generator emits service-graph + span-metrics into Prometheus via remote-write. |
| `datasource.yaml` | Grafana datasource fragment with `tracesToLogsV2` deep-link to Loki keyed on `correlation_id`, plus serviceMap and nodeGraph against Prometheus. |

## Wiring contract

| From | To | Mechanism |
|---|---|---|
| Application code | Tempo | OTLP/gRPC `tempo.monitoring.svc.cluster.local:4317` (configured by `services/_shared/otel/bootstrap.py` in T026) |
| Tempo | Prometheus | metrics-generator remote-write to `prometheus-kube-prometheus-prometheus.monitoring.svc:9090/api/v1/write` |
| Grafana | Tempo | Datasource UID `tempo` over HTTP 3100 |
| Tempo span | Loki line | Grafana `tracesToLogsV2` matcher on tag `correlation_id` |

## Install runbook

```sh
helm repo add grafana https://grafana.github.io/helm-charts
helm repo update

helm upgrade --install tempo grafana/tempo \
  --namespace monitoring \
  --version 1.10.1 \
  -f observability/tempo/values-staging.yaml \
  --wait

# Wire datasource: append datasource.yaml under
# `grafana.additionalDataSources` in the kube-prometheus-stack values
# OR ConfigMap-mount it with `grafana_datasource=1`.
```

## Verify (operator-gated)

```sh
# 1. Pod healthy + receiver listening:
kubectl -n monitoring get pods | grep tempo
kubectl -n monitoring port-forward svc/tempo 4317 &
nc -zv localhost 4317

# 2. End-to-end smoke (target acceptance for T025):
#    Send a sample OTLP trace from a debug pod, then look it up in Tempo.

kubectl -n crm-staging run otel-cli --rm -it --image=ghcr.io/equinix-labs/otel-cli:latest --restart=Never -- \
  span --service smoke --name acceptance-test \
  --otlp-endpoint http://tempo.monitoring.svc.cluster.local:4317 \
  --otlp-protocol grpc --duration 50ms

# 3. Look up the trace in Grafana → Explore → Tempo, search by service=smoke.
#    Expect: at least one span with name=acceptance-test in the last minute.
```

## Acceptance (T025)

> a sample trace appears in the Tempo UI and is linkable from Grafana.

The runbook above is the literal acceptance check. Operator-gated until a
cluster is reachable.

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| Tempo pod `OOMKilled` | metrics-generator on a noisy span pipeline | Drop span-metrics processor temporarily; raise `resources.limits.memory` |
| Service-graph in Grafana is empty | Prometheus remote-write rejects samples | `kubectl -n monitoring logs deploy/tempo` — should not log `remote write 4xx`; if so, check the Prometheus admission API and `--web.enable-remote-write-receiver` flag |
| `tracesToLogsV2` deep-link returns "no logs" | Loki line has the trace ID inside the JSON body but `correlation_id` is not promoted to a label | Confirm Promtail pipeline (T024) lifts `correlation_id` to labels |
| OTLP receiver refuses connections | Service port not exposed; chart default exposes only 3100 | Override `service.ports` in values-staging.yaml — already done above for 4317/4318 |
| `No traces yet` after T026 wiring | Sampler set too low | Default in T026 bootstrap is `parentbased_traceidratio=0.1` for staging; bump to `1.0` during smoke |

## Open follow-ups

- Object-store backend (`backend: s3`) when retention pushes past 30 GiB.
- Microservices mode + multi-region replication in Phase 4.
- TraceQL alerting rules once T030 obs smoke test is green.
