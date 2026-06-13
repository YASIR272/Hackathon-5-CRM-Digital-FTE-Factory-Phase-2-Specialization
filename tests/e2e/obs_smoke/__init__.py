"""T030 — end-to-end observability smoke test.

Standalone runner: a single synthetic request to the api `/healthz` endpoint
must produce a correlated trace in Tempo, a log line in Loki, and a metric
uptick in Prometheus, all keyed on the same `correlation_id` and visible
within 30 seconds.
"""
