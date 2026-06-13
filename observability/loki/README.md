# Loki + Promtail (T024)

Structured-log ingestion for every pod in `crm-staging`. Loki runs in
SingleBinary mode in the `monitoring` namespace; Promtail runs as a
DaemonSet on every node and tails `/var/log/pods/*`.

## Files

| File | Purpose |
|---|---|
| `values-staging.yaml` | Helm values for the `grafana/loki` chart in SingleBinary deployment mode. Filesystem storage, 14-day retention, ServiceMonitor labelled `release: prometheus` (T022 selector). Bundled Promtail subchart is **disabled** to avoid duplicate DaemonSets. |
| `promtail-values.yaml` | Helm values for the `grafana/promtail` chart. Pipeline parses JSON pod logs, lifts `level`, `service`, `correlation_id` into Loki labels, then pushes to `http://loki.monitoring.svc.cluster.local:3100/loki/api/v1/push`. |
| `datasource.yaml` | Grafana datasource provisioning fragment. Includes a `derivedFields` rule that deep-links `correlation_id` from Loki to the Tempo datasource installed by T025. |

## Label contract

The Promtail pipeline emits exactly three indexed labels per line:

| Label | Source field | Why |
|---|---|---|
| `level` | `level` | Filter on `{level="ERROR"}` for pages. |
| `service` | `service` | Per-service rate panels in the channel-health dashboard. |
| `correlation_id` | `correlation_id` | The whole point — single-ID lookup across signals. |

Anything else in the JSON stays inside the log line body and is queryable
via `|=` substring filters or `| json` parsing on demand.

The application contract is that every log line is a JSON object with at
minimum `time`, `level`, `service`, and `event` keys. `correlation_id` is
present once per request after T026 wires OTel context propagation; before
T026 it is best-effort.

## PII contract

Promtail does **NOT** re-redact log lines. The `services/_shared/logging`
module (`PIIRedactor` from T012) is the single source of redaction; every
service-side logger MUST go through it. If a raw PII field reaches
Promtail, that is a T012 violation, not a Loki configuration bug — fix
upstream.

## Install runbook

```sh
# 1. Loki itself.
helm repo add grafana https://grafana.github.io/helm-charts
helm repo update

helm upgrade --install loki grafana/loki \
  --namespace monitoring \
  --version 6.10.0 \
  -f observability/loki/values-staging.yaml \
  --wait

# 2. Promtail DaemonSet on every node (control-plane + worker).
helm upgrade --install promtail grafana/promtail \
  --namespace monitoring \
  --version 6.16.6 \
  -f observability/loki/promtail-values.yaml \
  --wait

# 3. Wire the datasource into Grafana. If you run kube-prometheus-stack
#    Grafana, append the contents of datasource.yaml under
#    `grafana.additionalDataSources` in observability/prometheus/values-staging.yaml
#    OR ConfigMap-mount it with `grafana_datasource=1` for the sidecar.
```

## Verify (operator-gated)

```sh
# A. Loki + Promtail healthy:
kubectl -n monitoring get pods | grep -E 'loki|promtail'
# Expect: 1 loki StatefulSet pod + 1 promtail DaemonSet pod per node, all Running.

# B. End-to-end smoke (target acceptance for T024):
CID=$(uuidgen)
kubectl -n crm-staging exec deploy/api -- python -c "
import json, sys, time
print(json.dumps({
    'time': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
    'level': 'INFO',
    'service': 'api',
    'correlation_id': '${CID}',
    'event': 'loki_smoke_test'
}))
" | head -1

# Wait ≤10s, then query Loki:
kubectl -n monitoring port-forward svc/loki 3100 &
sleep 2
curl -G -s 'http://localhost:3100/loki/api/v1/query_range' \
  --data-urlencode "query={correlation_id=\"${CID}\"}" \
  --data-urlencode "start=$(($(date +%s) - 60))000000000" \
  --data-urlencode "end=$(date +%s)000000000" \
  | python -m json.tool
# Expect: result.data.result has at least one stream with the smoke line.
```

## Acceptance (T024)

> a test log line from any pod is searchable in Loki by `correlation_id`
> within 10 seconds.

The runbook above is the literal acceptance check. It remains
operator-gated because there is no cluster reachable from the agent
sandbox at this time.

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| Promtail pods running but Loki has zero streams | `clients[0].url` host wrong; the Loki Service is named `loki` only when the helm release name is `loki` | Reinstall Loki with `--name loki` or update `promtail-values.yaml` with the actual Service DNS |
| `correlation_id` label missing | App is not emitting JSON, or the `json` stage in promtail-values.yaml fails to parse | `kubectl logs <pod>` and confirm output is single-line JSON; structlog/`python-json-logger` are the recommended emitters |
| High cardinality alerts on Loki | `correlation_id` is per-request and is therefore unbounded — labels must NOT explode | Verify `level`/`service`/`correlation_id` is the COMPLETE label set; do not add user-id, customer-id, or request-id as a label |
| Promtail crash-loops with `permission denied /var/log/pods` | Node SELinux/AppArmor policy blocks the host-path mount | Enable the `securityContext.privileged: true` on Promtail pods OR relabel the node mount; see grafana/promtail#3458 |
| 14-day retention not enforced | Compactor disabled or wrong storage backend | `kubectl -n monitoring logs deploy/loki -c compactor` — should log `running compaction` every 10m |

## Open follow-ups

- Multi-tenant auth (`auth_enabled: true`) when the Phase 4 namespace
  split lands.
- S3 backend swap when retention requirements push past the staging PVC.
- LogQL rules for the four T023 dashboards once the `event` taxonomy
  is locked (target: alongside T030 obs smoke test).
