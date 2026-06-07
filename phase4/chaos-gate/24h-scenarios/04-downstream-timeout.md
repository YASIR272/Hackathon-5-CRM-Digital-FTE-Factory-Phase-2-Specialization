# Scenario 04 — Downstream API Timeout (OpenAI)

**Window:** T+13:00 · **Gate criteria:** #7 (recovery), #8 (error budget)

## Hypothesis
When the OpenAI dependency times out or returns 5xx, the agents service applies
timeouts + retries with backoff, fails closed (no corrupt writes), and the
overall pipeline keeps ingesting — degraded, not down.

## Blast radius
`agents` service (LLM-dependent path). Ingest, dedup, and DB writes for
non-LLM flows continue.

## Inject
```bash
NS=crm-staging
# Inject a fault via the integration's fault-injection env, OR block egress:
kubectl -n $NS set env deploy/agents OPENAI_FAULT_INJECT=timeout
sleep 180
kubectl -n $NS set env deploy/agents OPENAI_FAULT_INJECT-

# Alt (network-level): apply a deny-egress NetworkPolicy to the OpenAI endpoint
# for the duration, then remove it.
```

## Observe
- Agents logs show timeout → retry → backoff, **not** unhandled exceptions.
- No partial/corrupt records written; failed items go to DLQ or retry queue.
- Error budget (Grafana) consumes but stays within tolerance; no cascade to API.

## Expected recovery
On dependency return, backlog drains within **≤ 5 min**; no manual fix needed.

## Kill switch
Remove the fault env / delete the egress-deny policy immediately.

## Pass / Fail
- ✅ PASS: graceful retry/backoff, no corrupt writes, auto-drain on recovery.
- ❌ FAIL: unhandled crash, corrupt records, or pipeline stalls permanently.

**Result:** ☐ PASS ☐ FAIL — backlog drain: ____min — observer: ______
