# 24-Hour Gate — Post-Run Spot-Check (T089)

After the 24-hour run ends (T+24h), manually verify **50 random customer
interactions** end-to-end. The automated scorecard proves aggregate health; this
spot-check catches **silent failures** — interactions that "succeeded" by the
metrics but were wrong, incomplete, or never reached the customer.

**Acceptance (T089): zero silent failures.** Every failure found must have been
detected and alerted during the run (i.e. it shows up in the incident log). A
failure that the system did *not* notice is a spot-check failure and a gate concern.

| | |
|---|---|
| **Run date** | `__________` |
| **Checked by** | `__________` |
| **Sample size** | 50 |
| **Passed** | `____` / 50 |
| **Silent failures** | `____` (must be **0**) |

---

## How to draw the sample

Pull 50 random `correlation_id`s spanning all three channels and the full 24h
window (so the sample isn't clustered in one quiet hour):

```sql
-- 50 random interactions across the run, channel-stratified
SELECT correlation_id, channel, created_at
FROM interactions
WHERE created_at BETWEEN :t0 AND :t24
ORDER BY random()
LIMIT 50;
```

Aim for roughly the traffic mix (≈20 webform / 17 gmail / 13 whatsapp). If a
channel is under-represented, top it up with a channel-filtered draw.

---

## Per-interaction verification

For **each** of the 50 `correlation_id`s, walk the full path and tick every box.
Use the internal API + the observability stack (the same trace-lookup procedure
as `docs/oncall-playbook.md#trace-lookup-procedure-t067`).

For correlation_id `__________________` (channel: `________`):

- ⬜ **Inbound captured** — message exists in `processed_messages` exactly once (no dup, no miss):
  ```sql
  SELECT count(*) FROM processed_messages WHERE message_id = :mid;  -- expect 1
  ```
- ⬜ **Ticket created** — exactly one ticket for this correlation:
  ```bash
  curl -s "$API/api/internal/tickets/by-correlation/$CID" | jq '.id, .channel, .status'
  ```
- ⬜ **Channel attribution correct** — ticket.channel matches the source channel.
- ⏝ **Identity resolved sanely** — customer record is the expected one (or correctly split-and-flagged):
  ```bash
  curl -s "$API/api/internal/customers/by-email/$EMAIL" | jq '.customer_id'
  ```
- ⬜ **Response generated & grounded** — a response exists, is on-brand for the channel, cites KB where expected, no pricing/refund leakage.
- ⬜ **Outbound delivered** — reply actually left the system on the correct channel (Gmail thread / WhatsApp session / webform follow-up email), not just enqueued.
- ⬜ **Trace complete** — Tempo shows ingress → Kafka → consumer → agent → DB → outbound for this `correlation_id`; Loki has the correlated log line.
- ⬜ **No silent failure** — if anything above is wrong, an alert/incident for it exists in the run log.

> Tip: record one row per interaction in the results table below as you go, rather
> than 50 copies of this block.

---

## Results Log

| # | Correlation ID | Channel | Inbound | Ticket | Attribution | Response | Outbound | Trace | Verdict |
|---|----------------|---------|---------|--------|-------------|----------|---------|-------|---------|
| 1 | | | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ PASS / ⬜ FAIL |
| 2 | | | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ PASS / ⬜ FAIL |
| … | | | | | | | | | |
| 50 | | | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ PASS / ⬜ FAIL |

*(Expand to 50 rows when running. Keep the completed table with the run artifacts.)*

---

## Failures Found

For every FAIL above, fill one row. The key question is the **last column**: was
it caught during the run?

| Correlation ID | Channel | Failure mode | Root cause | Detected & alerted during run? |
|----------------|---------|--------------|------------|--------------------------------|
| | | | | ⬜ YES (acceptable) / ⬜ NO (**silent — gate concern**) |

---

## Sign-Off

- **Total checked**: `50`
- **Passed**: `____`
- **Failed**: `____`
- **Silent failures (undetected)**: `____` — **must be 0 to pass**

**Spot-check result**: ⬜ **PASS** (zero silent failures) / ⬜ **FAIL**

**Checked by**: `_________________________`  **Date**: `__________`

Feed the totals into `docs/chaos-test-report.md#spot-check-results` (T090).

---

*Checklist T089 · Phase 3 24-hour gate · archive the completed log at `docs/artifacts/24h-run-<date>/spotcheck.md`.*
