# Database

PostgreSQL schema and migrations for the CRM Digital FTE Factory.

## Structure

- `schema.sql` — Baseline schema (Phase 2 tables: `customers`, `tickets`,
  `interactions`, `customer_memory`). Applied once on a fresh database.
- `migrations/` — Forward-only migration scripts. Each Phase 3 migration ships as a
  pair: `NNN_name.up.sql` + `NNN_name.down.sql`. Both are tested in CI
  (Testcontainers PostgreSQL 15).
- `create_kafka_topics.sh` — Helper for Kafka topic creation (not part of the
  database schema; kept here for operational grouping).

## Phase 3 migrations

| File                                       | Purpose                                                   |
|--------------------------------------------|-----------------------------------------------------------|
| `002_processed_messages.up.sql`            | Idempotency / dedup table keyed on `message_id`.          |
| `003_gmail_checkpoints.up.sql`             | Gmail `historyId` persistence for resumable ingestion.    |
| `004_secret_rotation_log.up.sql`           | Append-only audit of every secret rotation event.         |
| `005_pii_access_log.up.sql`                | Append-only audit of every PII read.                      |
| `006_customer_identity_resolution.up.sql`  | Deterministic identity-resolution rules + decision audit. |

Every `up.sql` has a matching `down.sql` in the same directory.

## How to apply

### Local (Docker Compose)

```bash
# From the repo root
docker compose -f deployments/docker-compose.yml exec -T postgres \
  psql -U crm_user -d crm_phase2 -f /docker-entrypoint-initdb.d/schema.sql

# Then each Phase 3 migration in numeric order
for f in database/migrations/0*_*.up.sql; do
  docker compose -f deployments/docker-compose.yml exec -T postgres \
    psql -U crm_user -d crm_phase2 < "$f"
done
```

### Staging (Kubernetes)

Migrations are applied via the alembic tooling already present in
`migrations/alembic.ini` + `migrations/env.py`. Phase 3 SQL files are picked up by
a pre-deploy Job; see `deployments/k8s/` for the Job manifest (added in M1).

## Rollback

`down.sql` files are the explicit rollback path. They are additive-safe: dropping a
Phase 3 table does not touch Phase 2 rows. Run down-migrations in reverse numeric
order. Every production rollback is preceded by a `pg_dump` snapshot held for 30 days.
