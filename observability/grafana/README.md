# Grafana — Phase 3 / T023

Minimal Grafana provisioning for Phase 3 M1: 4 dashboards, 1 Prometheus
datasource, 1 dashboard provider.

## Contents

- `provisioning/datasources.yaml` — wires Grafana to
  `http://prometheus:9090` (in-cluster DNS from `observability/prometheus`).
- `provisioning/dashboards.yaml` — dashboard provider pointing at
  `/var/lib/grafana/dashboards`, folder "Phase 3".
- `dashboards/` — 4 dashboard JSON files:
  - `api-slo.json` — API request rate, 5xx error ratio, p95 latency.
  - `kafka-consumer-lag.json` — consumer lag, consume rate.
  - `agent-cost.json` — agent USD spend rate, 24h total, p95 task latency, tokens/s.
  - `channel-health.json` — gmail/whatsapp inbound/outbound rates, webhook error ratios.
- `dashboards-configmap.yaml` — ConfigMap wrapper with stub data keys; see
  "Packaging the dashboards" below for the authoritative kubectl recipe.

All dashboards use a `${DS_PROMETHEUS}` template variable (type: `datasource`),
so they resolve to whatever Prometheus datasource Grafana has provisioned.

## Deploy (M1)

Preferred path: let the kube-prometheus-stack Grafana sidecar auto-pick the
ConfigMap via the `grafana_dashboard: "1"` label (already on the manifest).
Grafana is currently disabled in `observability/prometheus/values-staging.yaml`
at M1 — re-enable with:

```bash
helm upgrade prometheus prometheus-community/kube-prometheus-stack \
  -n monitoring \
  -f observability/prometheus/values-staging.yaml \
  --set grafana.enabled=true \
  --set grafana.sidecar.dashboards.enabled=true \
  --set grafana.sidecar.dashboards.label=grafana_dashboard
```

Then regenerate the dashboards ConfigMap from the on-disk JSON files and
apply:

```bash
kubectl -n crm-staging create configmap grafana-dashboards-phase3 \
  --from-file=observability/grafana/dashboards/ \
  -o yaml --dry-run=client | \
  kubectl label --local -f - grafana_dashboard=1 -o yaml --dry-run=client | \
  kubectl apply -f -
```

Alternative (raw Grafana pod): mount the `dashboards/` directory at
`/var/lib/grafana/dashboards` and the `provisioning/` directory at
`/etc/grafana/provisioning`; the provider + datasource will be picked up at
startup.

## Validation

- `python -c "import json,glob; [json.load(open(f)) for f in glob.glob('observability/grafana/dashboards/*.json')]"` — parses clean, no exceptions.
- `kubectl get cm grafana-dashboards-phase3 -n crm-staging` — should return
  4 data keys after the ConfigMap is regenerated from the JSON files.
- Grafana UI: open each dashboard; Prometheus queries return empty series
  (no `parse error` / `datasource not found`). Alerting rules deliberately
  omitted at M1.

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| "Datasource ${DS_PROMETHEUS} not found" | Datasource not provisioned or named differently | Check `provisioning/datasources.yaml` — datasource name must match the `query: prometheus` selector in each dashboard's `templating` block. |
| Dashboards panel shows "No data" | Prometheus scrape targets not UP yet | `kubectl port-forward svc/prometheus 9090` → `/targets` — verify every ServiceMonitor in `observability/prometheus/servicemonitors/` is UP. |
| ConfigMap too large (>1MB) | Too many dashboards or heavy panel plugins | Split into multiple ConfigMaps, one per dashboard family. Not a concern at M1. |
| Sidecar ignores ConfigMap | `grafana_dashboard=1` label missing or sidecar disabled | Verify label is on the ConfigMap **and** the sidecar is enabled in Helm values. |

## Scope boundary

- No Loki or Tempo datasources here — land with T024 (logs) and T025 (traces).
- No PrometheusRule / Alertmanager resources — explicit M1 constraint ("No complex alert rules yet").
- Placeholder PromQL is acceptable: the metric names (`http_requests_total`,
  `agent_llm_cost_usd_total`, `channel_messages_in_total`, etc.) are
  aspirational — they will be emitted by the services under T022's
  ServiceMonitors once the application-level instrumentation lands.
