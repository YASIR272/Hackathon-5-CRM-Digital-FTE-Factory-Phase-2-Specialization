# Prometheus (T022)

Scrapes `/metrics` on every Phase 2 service in `crm-staging` via
`kube-prometheus-stack` + ServiceMonitor CRs.

## Files

| File | Purpose |
|---|---|
| `values-staging.yaml` | Helm values for the `prometheus-community/kube-prometheus-stack` chart. Enables the Operator + Prometheus CR only (no Alertmanager, no Grafana — those arrive with T023). `serviceMonitorSelector: release=prometheus` so every ServiceMonitor in this directory is auto-discovered. |
| `servicemonitors/api.yaml` | ServiceMonitor for the api Service (port `http`, `/metrics`, 15s interval). |
| `servicemonitors/agents.yaml` | ServiceMonitor for the agents Service (port `http`). |
| `servicemonitors/kafka-consumer.yaml` | ServiceMonitor for the kafka-consumer Service (port `metrics`, dedicated port 8002). |
| `servicemonitors/gmail-integration.yaml` | ServiceMonitor for the gmail-integration Service (port `metrics`, dedicated port 8003). |
| `servicemonitors/whatsapp-integration.yaml` | ServiceMonitor for the whatsapp-integration Service (port `http`). |
| `prometheus.yml` | Legacy bootstrap static-scrape config from PHR 005. Kept for local/docker-compose dev only — **not** applied to the staging cluster. |

## Label contract

Every ServiceMonitor here carries the label `release: prometheus`. The
Prometheus CR's `serviceMonitorSelector` in `values-staging.yaml` matches
on that exact label. If you rename the Helm release, both sides must be
updated or the Operator will ignore the ServiceMonitors silently.

Each ServiceMonitor selects target Services by:

- `app.kubernetes.io/name: <svc>`
- `app.kubernetes.io/part-of: crm-phase3`

These match the labels on every Service under
`deployments/k8s/base/<svc>/service.yaml`.

## Port map

| Service | Service port name | Container port | /metrics host |
|---|---|---|---|
| api | `http` | 8000 | same port as HTTP API |
| agents | `http` | 8001 | same port as HTTP API |
| whatsapp-integration | `http` | 8004 | same port as HTTP API |
| kafka-consumer | `metrics` | 8002 | dedicated metrics port |
| gmail-integration | `metrics` | 8003 | dedicated metrics port |

Two of the services expose `/metrics` on a dedicated `metrics` port
because they have no public HTTP surface (kafka-consumer, gmail
integration). The other three share the API port since exposing metrics
there has zero cost.

## Install runbook

```sh
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo update

helm upgrade --install prometheus prometheus-community/kube-prometheus-stack \
  --namespace monitoring \
  --create-namespace \
  --version 62.7.0 \
  -f observability/prometheus/values-staging.yaml \
  --wait

kubectl apply -f observability/prometheus/servicemonitors/
```

## Verify

```sh
# 1. Operator + Prometheus CR are healthy:
kubectl -n monitoring get pods
kubectl -n monitoring get prometheuses

# 2. ServiceMonitors discovered:
kubectl -n crm-staging get servicemonitor
# Expect: api, agents, kafka-consumer, gmail-integration, whatsapp-integration

# 3. Targets visible in Prometheus:
kubectl -n monitoring port-forward svc/prometheus-kube-prometheus-prometheus 9090
# Browse http://localhost:9090/targets
# Expect: 5 jobs, each with UP=1
```

## Acceptance (operator-gated)

- `/metrics` endpoints of all five Phase 2 services are scraped.
- `UP == 1` for every target in the Prometheus UI `/targets` view.
- `up{job=~"api|agents|kafka-consumer|gmail-integration|whatsapp-integration"}`
  returns 5 series via PromQL.

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| ServiceMonitors present but `/targets` empty | `serviceMonitorSelector.matchLabels` on the Prometheus CR does not match the `release: prometheus` label on the ServiceMonitors | Confirm Helm release name is literally `prometheus`; re-deploy with `--name prometheus` or update both sides |
| Some jobs `UP=0` with `connection refused` | The container does not actually expose `/metrics` on the expected port | `kubectl exec <pod> -- wget -qO- localhost:<port>/metrics` to confirm from inside the pod |
| `too many samples` | Scrape interval too aggressive or a runaway cardinality counter | M1: none of our services should approach the limit; investigate `prometheus_tsdb_head_series` |
| Prometheus CR not created | Operator CRDs not installed | `kubectl get crd prometheuses.monitoring.coreos.com` — install the chart with `--wait` and let the admission webhook finish |
