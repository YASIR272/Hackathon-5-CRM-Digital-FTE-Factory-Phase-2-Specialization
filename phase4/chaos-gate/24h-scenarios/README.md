# 24h Gate — Chaos Scenarios

Scripted failure injections run during the 24-hour gate. Each scenario is a
controlled experiment with a **hypothesis, blast radius, kill switch, and
expected recovery**. Scheduling lives in `../24h-gate-plan.md` §4.

## Scenario index

| # | File                          | Injects                          | Gate criterion tested |
|---|-------------------------------|----------------------------------|-----------------------|
| 1 | `01-api-pod-kill.md`          | API pod termination              | #1 availability, #7   |
| 2 | `02-kafka-broker-loss.md`     | Kafka broker down                | #3 no message loss    |
| 3 | `03-db-saturation.md`         | DB connection saturation/failover| #2 latency, #7        |
| 4 | `04-downstream-timeout.md`    | OpenAI API timeout / 5xx         | #7 recovery, #8 budget|
| 5 | `05-secret-rotation.md`       | Secret rotated under load        | #10 rotation survives |
| 6 | `06-dlq-flood-drain.md`       | Poison messages → DLQ flood      | #6 DLQ drains to 0    |

## Rules

- **Run in schedule order**, one at a time, during the assigned window.
- **One observer records** start time, observed effect, recovery time, verdict
  into `../gate-results.md`.
- **Kill switch first.** If a scenario causes an unrecovered breach, execute the
  kill switch, mark the scenario FAILED, and follow the on-call playbook.
- **No injection in the final 2h** quiet window (gate-plan §4, T+22:00+).

## Scenario template (each file follows this)

1. **Hypothesis** — what should happen
2. **Blast radius** — what it can affect
3. **Inject** — exact command(s)
4. **Observe** — metric/signal + dashboard
5. **Expected recovery** — automatic, within N
6. **Kill switch** — how to stop it
7. **Pass/Fail** — explicit criterion
